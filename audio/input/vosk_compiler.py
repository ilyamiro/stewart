#!/usr/bin/env python3
"""
Vosk Model Vocabulary Compiler & Recompilation Utility

Alpha Cephei Vosk models with dynamic graph support (like vosk-model-small-ru,
vosk-model-small-en) store their vocabulary symbol table inside `graph/Gr.fst`
(both as InputSymbols and OutputSymbols in OpenFST format) and optionally
`graph/words.txt`.

When custom grammar or vocabulary is used, Kaldi's UpdateGrammarFst checks tokens
against this symbol table. If tokens are missing, Vosk ignores them with:
`WARNING (VoskAPI:UpdateGrammarFst():recognizer.cc:308) Ignoring word missing in vocabulary`.

This module provides functions to inspect, add custom words, and recompile the
symbol table within `Gr.fst` and `words.txt` directly without needing external
toolchain installations.
"""

import os
import sys
import struct
import shutil
import logging
from pathlib import Path
from typing import Iterable, Set, Tuple, List, Optional

log = logging.getLogger("vosk_compiler")

OPENFST_SYMBOL_TABLE_MAGIC = 0x7EB2FB74  # 2125667188 (little-endian: b't\xfb\xb2~')


def parse_symbol_table(data: bytes, offset: int) -> Tuple[int, bytes, int, List[Tuple[str, int]], int]:
    """
    Parses a single OpenFST SymbolTable from binary data at the given offset.
    Returns: (magic, name, available_key, [(symbol, key), ...], next_offset)
    """
    pos = offset
    magic = struct.unpack("<i", data[pos : pos + 4])[0]
    pos += 4
    name_len = struct.unpack("<i", data[pos : pos + 4])[0]
    pos += 4
    name = data[pos : pos + name_len]
    pos += name_len
    available_key, size = struct.unpack("<qq", data[pos : pos + 16])
    pos += 16

    symbols = []
    for _ in range(size):
        slen = struct.unpack("<i", data[pos : pos + 4])[0]
        pos += 4
        sym = data[pos : pos + slen].decode("utf-8", "ignore")
        pos += slen
        key = struct.unpack("<q", data[pos : pos + 8])[0]
        pos += 8
        symbols.append((sym, key))

    return magic, name, available_key, symbols, pos


def serialize_symbol_table(magic: int, name: bytes, available_key: int, symbols: List[Tuple[str, int]]) -> bytes:
    """Serializes a SymbolTable into OpenFST binary format."""
    out = bytearray()
    out.extend(struct.pack("<i", magic))
    out.extend(struct.pack("<i", len(name)))
    out.extend(name)
    out.extend(struct.pack("<qq", available_key, len(symbols)))
    for sym, key in symbols:
        sym_bytes = sym.encode("utf-8")
        out.extend(struct.pack("<i", len(sym_bytes)))
        out.extend(sym_bytes)
        out.extend(struct.pack("<q", key))
    return bytes(out)


def get_model_vocabulary(model_dir: str | Path) -> Set[str]:
    """
    Retrieves the complete set of vocabulary words currently compiled in the model.
    """
    model_path = Path(model_dir)
    gr_path = model_path / "graph" / "Gr.fst"
    words_txt = model_path / "graph" / "words.txt"

    if words_txt.exists():
        vocab = set()
        with open(words_txt, "r", encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split()
                if parts:
                    vocab.add(parts[0].lower())
        return vocab

    if not gr_path.exists():
        raise FileNotFoundError(f"Gr.fst not found at {gr_path}")

    with open(gr_path, "rb") as f:
        gr = f.read()

    # Find the first SymbolTable header magic
    pos = gr.find(b"t\xfb\xb2~")
    if pos == -1:
        raise ValueError(f"Could not locate SymbolTable in {gr_path}")

    _, _, _, symbols, _ = parse_symbol_table(gr, pos)
    return {s.lower() for s, _ in symbols}


def add_words_to_model(
    model_dir: str | Path,
    words: Iterable[str],
    backup: bool = True
) -> Tuple[int, int]:
    """
    Adds custom words into a Vosk model's vocabulary and recompiles its Gr.fst and words.txt.

    Args:
        model_dir: Directory of the Vosk model (containing graph/Gr.fst).
        words: Iterable of words to add.
        backup: Whether to create a .bak backup of Gr.fst if one doesn't exist.

    Returns:
        (added_count, total_vocabulary_size)
    """
    model_path = Path(model_dir)
    graph_dir = model_path / "graph"
    gr_path = graph_dir / "Gr.fst"
    words_txt_path = graph_dir / "words.txt"

    if not gr_path.exists():
        raise FileNotFoundError(f"Gr.fst not found at {gr_path}")

    if backup:
        bak_path = graph_dir / "Gr.fst.bak"
        if not bak_path.exists():
            shutil.copyfile(gr_path, bak_path)
            log.info(f"Created backup at {bak_path}")

    with open(gr_path, "rb") as f:
        gr = f.read()

    pos1 = gr.find(b"t\xfb\xb2~")
    if pos1 == -1:
        raise ValueError(f"Could not locate SymbolTable magic in {gr_path}")

    fst_header = gr[:pos1]

    # Parse Table 1 (InputSymbols)
    magic1, name1, avail1, symbols1, pos2 = parse_symbol_table(gr, pos1)

    # Parse Table 2 (OutputSymbols)
    magic2, name2, avail2, symbols2, fst_body_offset = parse_symbol_table(gr, pos2)
    fst_body = gr[fst_body_offset:]

    existing_words = {s.lower(): k for s, k in symbols1}
    next_key = max(avail1, avail2)

    added_count = 0
    clean_words = []
    for w in words:
        clean = w.strip().lower()
        if clean and clean not in existing_words and clean not in clean_words:
            clean_words.append(clean)

    if not clean_words:
        log.info("No new words to add; vocabulary is already up to date.")
        return 0, len(symbols1)

    for w in clean_words:
        symbols1.append((w, next_key))
        symbols2.append((w, next_key))
        existing_words[w] = next_key
        next_key += 1
        added_count += 1

    table1 = serialize_symbol_table(magic1, name1, next_key, symbols1)
    table2 = serialize_symbol_table(magic2, name2, next_key, symbols2)

    new_gr = fst_header + table1 + table2 + fst_body
    with open(gr_path, "wb") as f:
        f.write(new_gr)

    # Write updated words.txt for tools and diagnostic checks
    with open(words_txt_path, "w", encoding="utf-8") as f:
        for s, key in symbols1:
            f.write(f"{s} {key}\n")

    log.info(f"Recompiled {gr_path}: added {added_count} words (total: {len(symbols1)}).")
    return added_count, len(symbols1)


def recompile_model_vocabulary(model_dir: str | Path, new_words: Iterable[str]) -> Tuple[int, int]:
    """Convenience alias for add_words_to_model."""
    return add_words_to_model(model_dir, new_words)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Recompile Vosk model with custom words")
    parser.add_argument(
        "--model",
        type=str,
        default="audio/input/models/vosk-model-small-ru",
        help="Path to the Vosk model directory"
    )
    parser.add_argument(
        "--words",
        type=str,
        default="",
        help="Comma or space-separated list of words to add"
    )
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Text file with words to add (one word per line)"
    )
    args = parser.parse_args()

    words_to_add = []
    if args.words:
        for item in args.words.replace(",", " ").split():
            clean = item.strip().lower()
            if clean:
                words_to_add.append(clean)

    if args.file and os.path.exists(args.file):
        with open(args.file, "r", encoding="utf-8") as f:
            for line in f:
                for item in line.strip().split():
                    clean = item.strip().lower()
                    if clean:
                        words_to_add.append(clean)

    if not words_to_add:
        print("No words specified. Provide --words 'word1,word2' or --file words.txt")
        sys.exit(1)

    added, total = add_words_to_model(args.model, words_to_add)
    print(f"Successfully recompiled model '{args.model}': added {added} new words (total vocabulary: {total})")


if __name__ == "__main__":
    main()
