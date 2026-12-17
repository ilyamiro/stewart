"""
Short follow-ups to the voice command said last, within WINDOW seconds: "ещё" after "громче", "и телеграм" after
"открой браузер", "то же самое для браузера".
"""
from api.commands import filler
from app import wake

WINDOW = 25.0
_SAME_CUES = (
    ("то", "же", "самое"), ("тоже", "самое"), ("and", "the", "same"), ("the", "same"),
    ("а", "ещё"), ("а", "еще"), ("и",), ("ещё",), ("еще",),
    ("также",), ("тоже",), ("and",), ("also",), ("same",),
)
_MORE_WORDS = {"ещё", "еще", "опять", "more", "again"}


def resolve(request: str, last, manager, is_quantity, triggers) -> str:
    """What `request` says as a follow-up to the command `last`, or `request` itself if it is none."""
    tokens = wake.without(manager.tokenize(request), triggers)
    if not tokens:
        return request
    words = [t.clean for t in tokens]

    # "ещё" / "ещё на 10" / "a bit more" after a relative adjustment (volume, brightness, track, workspace).
    if last.repeatable and last.parameters.get("command") != "set" and any(w in _MORE_WORDS for w in words):
        kind = last.quantity if isinstance(last.quantity, str) else None
        if all(w in _MORE_WORDS or filler(w) or (last.quantity and is_quantity(w, kind)) for w in words):
            extras = [t.text for t in tokens if t.clean not in _MORE_WORDS]
            base = " ".join(last.keywords)
            return f"{base} {' '.join(extras)}".strip() if extras else base

    # "и телеграм" / "то же самое для браузера" / "and the same for telegram".
    if len(last.keywords) >= 2:
        for cue in _SAME_CUES:
            cue_length = len(cue)
            if len(words) > cue_length and tuple(words[:cue_length]) == cue:
                rest = tokens[cue_length:]
                while rest and (rest[0].clean in ("для", "с", "for", "with") or filler(rest[0].clean)):
                    rest = rest[1:]
                if not rest:
                    continue
                rewritten = f"{last.keywords[0]} {' '.join(t.text for t in rest)}"
                rewritten_tokens, rewritten_matches = manager.match(rewritten)
                if (rewritten_matches and not any(match.command.exact for match, _ in rewritten_matches)
                        and manager.understood(rewritten_tokens, rewritten_matches, is_quantity)):
                    return rewritten
    return request
