import functools
import logging
import re
from typing import List, Dict, Optional, Any, Set, Tuple, Callable

import pymorphy3

log = logging.getLogger("API: commands")

CONNECTORS = {
    "and", "then", "also", "after", "that", "please", "now", "so", "to",
    "и", "потом", "затем", "также", "пожалуйста", "сейчас", "давай", "чтобы"
}

COMMON_NOISE = {
    "right", "now", "the", "a", "an", "please", "just", "for",
    "thank", "you", "so", "much", "thanks", "very",
    "сейчас", "прямо", "пожалуйста", "спасибо", "большое"
}

# Words that add nothing to a command they are said with ("сделай мне чуть потише"); filler() also knows the Russian
# ones by their part of speech. Others may change what is meant, see Manager.understood().
FILLERS = CONNECTORS | COMMON_NOISE | {
    "to", "by", "at", "on", "in", "of", "me", "my", "it", "this", "is", "bit", "little", "can", "could",
    "um", "uh", "hmm", "well", "ok", "okay", "hey", "hi", "great", "cool", "alright",
    # Their part of speech is also that of words that change the request ("завтра", "обратно", "если"): reactions
    # to the last answer and the like, said before getting to the point ("понял, а можешь открыть ...").
    "а", "ли", "так", "чуть", "немного", "теперь", "тогда", "привет", "хей", "слушай", "слышишь", "понял", "можешь",
    "ладно", "хорошо", "отлично", "понятно", "прикольно", "круто", "супер",
}

# Said shortly before a command marked `exact`, these mean it is not being requested ("don" is how
# "don't" is tokenized).
NEGATIONS = {"not", "dont", "don", "never", "не", "ни"}
NEGATION_REACH = 3

# Russian words said around a command without changing it, by part of speech: interjections, particles, prepositions
# and parenthetical words ("э", "ну", "же", "к", "короче"), and the pronouns of the speaker, the listener and what is
# pointed at, in any form ("мне", "тебя", "мою", "эту"). Hesitations ("эээ", "ммм") are not in the dictionary.
FILLER_PARTS = {"INTJ", "PRCL", "PREP"}
FILLER_PRONOUNS = {"я", "ты", "мы", "вы", "мой", "твой", "наш", "ваш", "свой", "этот"}
HESITATION = re.compile(r"э+м*|м+|х+м+|а+|о+")
# Words of those parts of speech that do change the request.
MEANINGFUL = NEGATIONS | {"нет", "все", "всё", "разве", "неужели", "максимум"}

_morph = pymorphy3.MorphAnalyzer()


@functools.lru_cache(maxsize=4096)
def filler(word: str) -> bool:
    """Whether a word of a request, in lowercase, adds nothing to the command it is said with."""
    if word in FILLERS or HESITATION.fullmatch(word):
        return True
    if word in MEANINGFUL or not re.search("[а-яё]", word):
        return False
    parse = _morph.parse(word)[0]
    return parse.tag.POS in FILLER_PARTS or "Prnt" in parse.tag or parse.normal_form in FILLER_PRONOUNS

# Shorter words are only matched as they are: too little of them is left to tell them apart.
MIN_INEXACT_LENGTH = 4

_PUNCT_TABLE = str.maketrans(
    ",.!?;:()[]{}\"'`~*¿¡",
    "                   "
)


def _fast_levenshtein(s1: str, s2: str, max_dist: int = 2) -> int:
    if s1 == s2:
        return 0
    l1, l2 = len(s1), len(s2)
    if abs(l1 - l2) > max_dist:
        return max_dist + 1
    if l1 > l2:
        s1, s2 = s2, s1
        l1, l2 = l2, l1
    prev = list(range(l1 + 1))
    curr = [0] * (l1 + 1)
    for j in range(1, l2 + 1):
        curr[0] = j
        ch2 = s2[j - 1]
        min_in_row = curr[0]
        for i in range(1, l1 + 1):
            cost = 0 if s1[i - 1] == ch2 else 1
            val = min(prev[i] + 1, curr[i - 1] + 1, prev[i - 1] + cost)
            curr[i] = val
            if val < min_in_row:
                min_in_row = val
        if min_in_row > max_dist:
            return max_dist + 1
        prev, curr = curr, prev
    return prev[l1]


class Command:
    def __init__(self, keywords: List[str], action: str, synonyms: Dict[str, List[str]] = None, responses: List = None,
                 parameters: Dict = None, continues: bool = False, equivalents: List = None, tts: bool = False,
                 exact: bool = False, quantity: bool = False, show: Dict = None):
        if synonyms is None:
            synonyms = {}
        if parameters is None:
            parameters = {}
        if responses is None:
            responses = []
        if equivalents is None:
            equivalents = []

        self.keywords = [k.lower().strip() for k in keywords]
        self.synonyms = {k.lower().strip(): [s.lower().strip() for s in v] for k, v in synonyms.items()}
        self.responses = responses
        self.action = action
        self.parameters = parameters
        self.continues = continues
        self.equivalents = equivalents
        self.tts = tts
        self.exact = exact  # no fuzzy word matches and no negation before it (shutdown and the like)
        self.quantity = quantity  # command accepts numbers, units, ordinals or durations in its context
        self.show = show  # how the desktop app shows it, see api/shown.py
        self._action_callable = None

        self._all_words_set = set(self.keywords)
        self._synonym_to_key_map = {}
        for kw, syns in self.synonyms.items():
            for syn in syns:
                self._all_words_set.add(syn)
                self._synonym_to_key_map[syn] = kw

        self._req_groups = [
            frozenset([kw] + self.synonyms.get(kw, []))
            for kw in self.keywords
        ]
        self._all_req_words = frozenset().union(*self._req_groups) if self._req_groups else frozenset()

    def copy(self, keywords):
        return Command(keywords, self.action, self.synonyms, self.responses, self.parameters, self.continues,
                       tts=self.tts, exact=self.exact, quantity=self.quantity, show=self.show)


class Token:
    __slots__ = ('text', 'clean', 'start_char', 'end_char', 'index')

    def __init__(self, text: str, clean: str, start_char: int, end_char: int, index: int):
        self.text = text
        self.clean = clean
        self.start_char = start_char
        self.end_char = end_char
        self.index = index


class CandidateMatch:
    __slots__ = ('command', 'start', 'end', 'matched_indices', 'in_order', 'k_len', 'span', 'score', 'exact_count')

    def __init__(self, command: Command, start: int, end: int, matched_indices: Tuple[int, ...], in_order: bool, k_len: int, exact_count: int = -1):
        self.command = command
        self.start = start
        self.end = end
        self.matched_indices = matched_indices
        self.in_order = in_order
        self.k_len = k_len
        self.exact_count = k_len if exact_count < 0 else exact_count
        self.span = end - start + 1
        fuzzy_penalty = (k_len - self.exact_count) * 150
        self.score = (k_len * 1000) - (self.span * 10) + (50 if in_order else 0) - fuzzy_penalty


class Manager:
    """
    `stem` gives a word without its ending (utils/lang/<lang>.py). Words of one stem stand for each other in
    commands of several words, unless the command is `exact`.
    """
    def __init__(self, stem: Callable[[str], str] = lambda word: word):
        self.Command = Command
        self._stem = stem
        self.commands: List[Command] = []
        self._first_keywords = {}
        self._commands_by_first_kw = {}
        self._all_first_words = set()
        self._all_known_words: Set[str] = set()
        self._word_to_cmd_indices: Dict[str, List[int]] = {}
        self._fuzzy_word_cache: Dict[str, Optional[str]] = {}
        self._words_by_len: Dict[int, List[str]] = {}
        self._words_by_stem: Dict[str, Set[str]] = {}
        self._query_cache: Dict[str, List] = {}

    def find(self, request: str):
        return self.find_algorithmic(request)

    def _rebuild_index(self):
        self._first_keywords = {}
        self._commands_by_first_kw = {}
        self._all_first_words = set()
        self._all_known_words = set()
        self._word_to_cmd_indices = {}
        self._fuzzy_word_cache = {}
        self._words_by_len = {}
        self._words_by_stem = {}
        self._query_cache.clear()

        for idx, command in enumerate(self.commands):
            first_kw = command.keywords[0]
            self._first_keywords[first_kw] = command
            self._all_first_words.add(first_kw)
            self._commands_by_first_kw.setdefault(first_kw, []).append(command)

            for synonym in command.synonyms.get(first_kw, []):
                self._first_keywords[synonym] = command
                self._all_first_words.add(synonym)
                self._commands_by_first_kw.setdefault(synonym, []).append(command)

            for word in command._all_req_words:
                self._all_known_words.add(word)
                self._word_to_cmd_indices.setdefault(word, []).append(idx)

        for word in self._all_known_words:
            self._words_by_len.setdefault(len(word), []).append(word)
            if len(word) >= MIN_INEXACT_LENGTH:
                self._words_by_stem.setdefault(self._stem(word), set()).add(word)

    def _other_forms(self, word: str) -> Set[str]:
        """The known words that differ from `word` only in the ending ("свободный" for "свободной")."""
        if len(word) < MIN_INEXACT_LENGTH:
            return set()
        return self._words_by_stem.get(self._stem(word), set()) - {word}

    def _closest_known_word(self, word: str) -> Optional[str]:
        if word in self._all_known_words:
            return word
        if word in self._fuzzy_word_cache:
            return self._fuzzy_word_cache[word]
        w_len = len(word)
        if w_len < MIN_INEXACT_LENGTH:
            self._fuzzy_word_cache[word] = None
            return None
        max_dist = 1 if w_len <= 5 else 2
        best_word = None
        best_sim = 0.0
        for l in range(max(1, w_len - max_dist), w_len + max_dist + 1):
            for cand in self._words_by_len.get(l, []):
                dist = _fast_levenshtein(word, cand, max_dist=max_dist)
                if dist <= max_dist:
                    sim = 1.0 - (dist / max(w_len, l))
                    if sim >= 0.75 and sim > best_sim:
                        best_sim = sim
                        best_word = cand
        self._fuzzy_word_cache[word] = best_word
        return best_word

    def add(self, *commands: Command):
        """
        Add one or more Command instances to the manager.
        """
        changed = False
        for command in commands:
            if isinstance(command, Command):
                for cmd in self.commands[:]:
                    if cmd.keywords == command.keywords:
                        self.commands.remove(cmd)
                self.commands.append(command)
                for equivalent in command.equivalents:
                    self.commands.append(command.copy(equivalent))
                changed = True
            else:
                raise TypeError(f"Expected Command instance, got {type(command).__name__}")
        if changed:
            self._rebuild_index()

    def add_from_config(self, shared: Optional[Dict[str, Any]], local: Optional[Dict[str, Any]], source: str = ""):
        """
        Adds the commands of a commands.yaml (`shared`: id -> action, show, parameters, tts, continues, exact and, for
        a command per link, `parameter` + `links` id -> value) said with the phrases of a language file
        (`local`: id -> phrases, synonyms, responses, links id -> phrase(s)).
        `phrases` lists the command and its equivalents; with `links` each phrase is followed by each link
        phrase, and the link's value becomes parameters[<parameter>]. A `local` entry with its own `action`
        needs no shared entry.
        """
        shared, local = shared or {}, local or {}
        for cid in shared.keys() - local.keys():
            log.warning(f"{source}: command '{cid}' has no phrases in this language")

        built = []
        for cid, said in local.items():
            entry = {**shared.get(cid, {}), **said}
            if "action" not in entry:
                log.warning(f"{source}: command '{cid}' is not in commands.yaml")
                continue
            phrases = [p.split() for p in entry.get("phrases") or []]
            params = dict(entry.get("parameters") or {})
            options = dict(responses=entry.get("responses") or [], synonyms=entry.get("synonyms") or {},
                           tts=entry.get("tts", False), continues=entry.get("continues", False),
                           exact=entry.get("exact", False), quantity=entry.get("quantity", False),
                           show=entry.get("show"))
            if "parameter" not in entry:
                built.append(Command(phrases[0], entry["action"], parameters=params, equivalents=phrases[1:],
                                     **options))
                continue
            values = shared.get(cid, {}).get("links") or {}
            for link, link_phrases in (said.get("links") or {}).items():
                if link not in values:
                    log.warning(f"{source}: link '{link}' of command '{cid}' is not in commands.yaml")
                    continue
                for link_phrase in [link_phrases] if isinstance(link_phrases, str) else link_phrases:
                    for phrase in phrases:
                        built.append(Command([*phrase, *link_phrase.split()], entry["action"],
                                             parameters={**params, entry["parameter"]: values[link]}, **options))
        self.add(*built)

    def construct_recognizer_string(self):
        words = set(self._all_known_words)
        for command in self.commands:
            words.update(command.keywords)
            for synonyms in command.synonyms.values():
                words.update(synonyms)
        return " ".join(sorted(words))

    def get_all_vocabulary(self) -> Dict[str, Any]:
        return {
            "words": set(self._all_known_words),
            "phrases": [" ".join(cmd.keywords) for cmd in self.commands],
        }

    @staticmethod
    def _tokenize(request: str) -> List[Token]:
        tokens = []
        for m in re.finditer(r"[^\s,!?;:()[\]{}\"'`~*.]+", request):
            text = m.group(0)
            clean = text.lower()
            tokens.append(Token(text, clean, m.start(), m.end(), len(tokens)))
        return tokens

    def find_algorithmic(self, request: str):
        cached = self._query_cache.get(request)
        if cached is not None:
            return [[c[0], c[1]] for c in cached]

        if not request or not request.strip():
            return []

        tokens, matches = self.match(request)
        if not tokens:
            return []

        final_results = [[match.command, context] for match, context in matches]
        if len(self._query_cache) < 1000:
            self._query_cache[request] = [[c[0], c[1]] for c in final_results]
        return final_results

    def match(self, request: str) -> Tuple[List[Token], List[Tuple[CandidateMatch, str]]]:
        """
        The tokens of `request` and the commands found in it, in order, each with its position (start/end
        token index) and context; find() returns the same commands and contexts. Not cached.
        """
        tokens = self._tokenize(request)
        if not tokens:
            return [], []

        query_words = set(t.clean for t in tokens)
        fuzzy_word_map = {}
        for t in tokens:
            if t.clean not in self._all_known_words:
                closest = self._closest_known_word(t.clean)
                if closest:
                    fuzzy_word_map[t.clean] = closest

        other_forms = {w: self._other_forms(w) for w in query_words}

        all_query_words = query_words.union(fuzzy_word_map.values(), *other_forms.values())
        if all_query_words.isdisjoint(self._all_known_words):
            return tokens, []

        candidate_cmd_indices = set()
        for w in all_query_words:
            if w in self._word_to_cmd_indices:
                candidate_cmd_indices.update(self._word_to_cmd_indices[w])

        candidates: List[CandidateMatch] = []
        max_gap = 4

        for cmd_idx in candidate_cmd_indices:
            cmd = self.commands[cmd_idx]
            req_groups = cmd._req_groups
            k_len = len(req_groups)

            pos_lists = []
            possible = True
            for group in req_groups:
                positions = []
                for t in tokens:
                    if t.clean in group:
                        positions.append((t.index, 1))
                    elif t.clean in fuzzy_word_map and fuzzy_word_map[t.clean] in group:
                        positions.append((t.index, 0))
                    elif k_len > 1 and not group.isdisjoint(other_forms[t.clean]):
                        # Not for one word, which has no other word to confirm it.
                        positions.append((t.index, 0))
                if not positions:
                    possible = False
                    break
                pos_lists.append(positions)

            if not possible:
                continue

            if k_len == 1:
                for p, is_exact in pos_lists[0]:
                    candidates.append(CandidateMatch(cmd, p, p, (p,), True, 1, is_exact))

            elif k_len == 2:
                for p0, e0 in pos_lists[0]:
                    for p1, e1 in pos_lists[1]:
                        if p0 == p1:
                            continue
                        gap = abs(p0 - p1) - 1
                        if gap > max_gap:
                            continue
                        start = min(p0, p1)
                        end = max(p0, p1)
                        in_order = (p0 < p1)
                        candidates.append(CandidateMatch(cmd, start, end, (p0, p1), in_order, 2, e0 + e1))

            elif k_len == 3:
                for p0, e0 in pos_lists[0]:
                    for p1, e1 in pos_lists[1]:
                        if p0 == p1:
                            continue
                        for p2, e2 in pos_lists[2]:
                            if p2 == p0 or p2 == p1:
                                continue
                            indices = (p0, p1, p2)
                            start = min(indices)
                            end = max(indices)
                            span = end - start + 1
                            if span - 3 > max_gap * 2:
                                continue
                            in_order = (p0 < p1 < p2)
                            candidates.append(CandidateMatch(cmd, start, end, indices, in_order, 3, e0 + e1 + e2))

            else:
                def search_comb(group_idx, current_items):
                    if group_idx == k_len:
                        current_indices = [item[0] for item in current_items]
                        start = min(current_indices)
                        end = max(current_indices)
                        span = end - start + 1
                        if span - k_len <= max_gap * (k_len - 1):
                            in_order = all(current_indices[i] < current_indices[i + 1] for i in range(k_len - 1))
                            exact_count = sum(item[1] for item in current_items)
                            candidates.append(CandidateMatch(cmd, start, end, tuple(current_indices), in_order, k_len, exact_count))
                        return
                    for p_item in pos_lists[group_idx]:
                        if p_item[0] not in [it[0] for it in current_items]:
                            search_comb(group_idx + 1, current_items + [p_item])

                search_comb(0, [])

        candidates = [c for c in candidates if not c.command.exact or self._is_exact_request(c, tokens)]
        if not candidates:
            return tokens, []

        candidates.sort(key=lambda c: (c.end, -c.score))

        n = len(candidates)
        dp: List[Tuple[float, List[CandidateMatch]]] = [(0, [])] * (n + 1)

        for i in range(1, n + 1):
            curr = candidates[i - 1]
            curr_indices_set = set(curr.matched_indices)

            best_without = dp[i - 1]

            best_prev_score = 0
            best_prev_list = []
            for j in range(i - 1, 0, -1):
                prev_cands = dp[j][1]
                overlap = False
                for p in prev_cands:
                    if not set(p.matched_indices).isdisjoint(curr_indices_set):
                        overlap = True
                        break
                    if max(p.start, curr.start) <= min(p.end, curr.end):
                        overlap = True
                        break
                if not overlap:
                    if dp[j][0] > best_prev_score:
                        best_prev_score = dp[j][0]
                        best_prev_list = prev_cands

            with_score = curr.score + best_prev_score
            with_list = best_prev_list + [curr]

            if with_score > best_without[0]:
                dp[i] = (with_score, with_list)
            else:
                dp[i] = best_without

        selected = dp[n][1]
        selected.sort(key=lambda c: c.start)

        matches = []
        m = len(selected)
        for i, match in enumerate(selected):
            next_start = selected[i + 1].start if i + 1 < m else len(tokens)
            matches.append((match, self.context(match.command, tokens, match.end, next_start, i + 1 < m)))
        return tokens, matches

    @staticmethod
    def _is_exact_request(match: CandidateMatch, tokens: List[Token]) -> bool:
        before = tokens[max(0, match.start - NEGATION_REACH):match.end + 1]
        return match.exact_count == match.k_len and not any(t.clean in NEGATIONS for t in before)

    def understood(self, tokens: List[Token], matches: List[Tuple[CandidateMatch, str]], is_quantity) -> bool:
        """
        Whether the commands of match() account for everything said: what is left are fillers, quantities
        (`is_quantity(word)`) and the free text of `continues` commands. Anything else ("open the files *where I
        wrote about physics*", "*don't* open telegram") means the request is not, or not only, those commands.
        A one-word command must have been said exactly.
        """
        return (bool(matches) and all(match.k_len > 1 or match.exact_count for match, _ in matches)
                and not self.unaccounted(tokens, matches, is_quantity))

    @staticmethod
    def unaccounted(tokens: List[Token], matches: List[Tuple[CandidateMatch, str]], is_quantity) -> List[str]:
        """The words that keep the request from being understood(): all of them if no command was found."""
        explained = set()
        quantity_allowed = set()
        total = max((t.index for t in tokens), default=-1) + 1
        for i, (match, _) in enumerate(matches):
            if match.k_len == 1 and not match.exact_count:
                continue  # a one-word command said inexactly explains nothing
            explained.update(match.matched_indices)
            next_start = matches[i + 1][0].start if i + 1 < len(matches) else total
            if match.command.continues:
                explained.update(range(match.end + 1, next_start))
            if match.command.quantity:
                prev_end = matches[i - 1][0].end + 1 if i > 0 else 0
                quantity_allowed.update(range(prev_end, next_start))
        return [t.clean for t in tokens if t.index not in explained and not filler(t.clean)
                and not (t.index in quantity_allowed and is_quantity(t.clean))]

    @staticmethod
    def said(request: str, tokens: List[Token], start: int, next_start: int) -> str:
        """
        The part of `request` that belongs to a command matched from token `start`, up to the next command
        (at `next_start`); the first command (`start` 0) also gets the words before it.
        """
        return request[tokens[start].start_char:tokens[next_start - 1].end_char]

    @staticmethod
    def context(cmd: Command, tokens: List[Token], end: int, next_start: int, has_next: bool) -> str:
        """The context of `cmd` matched up to token `end`: the words before the next command (at `next_start`)."""
        subsequent_words = [tokens[idx] for idx in range(end + 1, next_start)]

        if has_next:
            while subsequent_words and subsequent_words[-1].clean in CONNECTORS:
                subsequent_words.pop()

        if cmd.continues:
            while subsequent_words and subsequent_words[0].clean in CONNECTORS:
                subsequent_words.pop(0)
            payload_words = [t.text for t in subsequent_words]
            return " ".join(payload_words).strip()

        filtered = [t for t in subsequent_words if t.clean not in CONNECTORS]
        clean_words = [t.clean for t in filtered]
        if not filtered or all(w in COMMON_NOISE for w in clean_words):
            return ""
        return " ".join(t.text for t in filtered).strip()

    def command_start_after(self, tokens: List[Token], end: int) -> Optional[int]:
        """
        Index of the first token after `end` that, with the token after it, begins a command (its first two
        keywords, in order), or None. One word is not enough: words such as "на" begin commands too.
        """
        words = [t.clean if t.clean in self._all_known_words else (self._closest_known_word(t.clean) or t.clean)
                 for t in tokens]
        for j in range(end + 1, len(words) - 1):
            if words[j] in self._all_first_words and self.get_matching_commands(words[j:j + 2]):
                return j
        return None

    @staticmethod
    def is_constructed(keywords, constructed, synonyms):
        if len(constructed) > len(keywords):
            return False

        for i, sub_item in enumerate(constructed):
            main_item = keywords[i]
            if sub_item != main_item and sub_item not in synonyms.get(main_item, []):
                return False

        return True

    @staticmethod
    def map_words_to_indexes(words, word_list):
        word_map = {}
        for index in range(len(words) - 1, -1, -1):
            w = words[index]
            if w in word_list:
                word_map[index] = w
        return word_map

    def get_matching_commands(self, keywords):
        if not keywords:
            return self.commands
        first = keywords[0]
        candidates = self._commands_by_first_kw.get(first, [])
        if not candidates:
            return []
        if len(keywords) == 1:
            return candidates
        commands = []
        for cmd in candidates:
            if self.is_constructed(cmd.keywords, keywords, cmd.synonyms):
                commands.append(cmd)

        return commands

