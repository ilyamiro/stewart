"""
The agent's models, and switching between them: by voice (plugins/antigravity/actions.py) and with `stewart --model`,
which is also how the agent switches its own.

Antigravity lists each model once per thinking level, named in its title: gemini-4-neon-high, "Gemini 4 Neon (High)".
"""
import json
import re
import socket

from utils.system import socket_path

KEY = "plugins.antigravity.model"
LADDER = "plugins.antigravity.ladder"
LEVELS = ["minimal", "low", "medium", "high", "xhigh", "max"]  # from the least thinking to the most
STEPS = {"smarter": 1, "faster": -1, "higher": 1, "lower": -1}
USAGE = "stewart --model [NAME | smarter | faster] [low | medium | high | xhigh | higher | lower]"


def parts(title: str) -> tuple:
    """The name and the level in a model's title; the level is None if it has none."""
    found = re.fullmatch(r"(.+) \((\w+)\)", title)
    return (found[1], found[2].lower()) if found and found[2].lower() in LEVELS else (title, None)


def choose(models: list, current: str, ladder: list, name: str = None, level: str = None) -> dict | None:
    """
    The one of `models` ({value, title}) that is wanted, or None if there is no such: `name` is a part of its name,
    "smarter" or "faster" (the next one in `ladder`, names from the fastest to the smartest), `level` one of LEVELS,
    "higher" or "lower". What is not given stays as it is in `current`, or as near to it as the model allows.
    """
    grouped = {}
    for model in models:
        title, its_level = parts(model["title"])
        grouped.setdefault(title, {})[its_level] = model
    now, now_level = next((parts(model["title"]) for model in models if model["value"] == current), (None, None))

    def named(wanted):
        return next((title for title in grouped if wanted.lower() in title.lower()), None)

    title = now
    if name in ("smarter", "faster"):
        steps = [found for found in map(named, ladder) if found]
        if now not in steps:
            return None
        title = steps[min(max(steps.index(now) + STEPS[name], 0), len(steps) - 1)]
    elif name:
        title = named(name)
    if title is None:
        return None
    variants = grouped[title]
    levels = sorted((found for found in variants if found), key=LEVELS.index)
    if not levels:
        return next(iter(variants.values()))
    if level in ("higher", "lower"):
        at = levels.index(now_level) if title == now and now_level in levels else _nearest(levels, now_level)
        return variants[levels[min(max(at + STEPS[level], 0), len(levels) - 1)]]
    return variants[levels[_nearest(levels, level or now_level)]]


def _nearest(levels: list, level: str | None) -> int:
    wanted = LEVELS.index(level or "medium")
    return min(range(len(levels)), key=lambda i: abs(LEVELS.index(levels[i]) - wanted))


def overview(models: list) -> str:
    """The models with their levels: "Gemini 4 Neon (low, medium, high); …"."""
    grouped = {}
    for model in models:
        title, level = parts(model["title"])
        grouped.setdefault(title, []).extend([level] if level else [])
    return "; ".join(f"{title} ({', '.join(sorted(levels, key=LEVELS.index))})" if levels else title
                     for title, levels in grouped.items())


def switch(words: list) -> str:
    """Has the running Stewart switch to the model described by `words`, see USAGE; says what came of it."""
    words = [word.lower() for word in words]
    level = next((word for word in words if word in LEVELS or word in ("higher", "lower")), None)
    name = " ".join(word for word in words if word != level) or None
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        try:
            connection.connect(str(socket_path()))
        except OSError:
            raise ValueError("Stewart is not running") from None
        lines = connection.makefile("r", encoding="utf-8")

        def receive(kind):
            for line in lines:
                message = json.loads(line)
                if message["type"] == kind:
                    return message
            raise ValueError("Stewart ended the connection")

        def ask(**message):
            connection.sendall(json.dumps(message).encode() + b"\n")
            reply = receive("settings")
            if reply.get("error"):
                raise ValueError(reply["error"])
            return reply["values"]

        models = receive("status")["models"]
        values = ask(type="settings")
        titles = {model["value"]: model["title"] for model in models}
        current = values[KEY]
        if not words:
            return f"Now: {titles.get(current, current)}\nThere are: {overview(models)}\n{USAGE}"
        wanted = next((model for model in models if model["value"] == name), None) or choose(
            models, current, values[LADDER], name, level)
        if wanted is None:
            raise ValueError(f"There is no such model. There are: {overview(models)}")
        if wanted["value"] == current:
            return f"It is already {wanted['title']}" + (", there is none further that way" if STEPS.keys() & set(words) else "")
        ask(type="set", key=KEY, value=wanted["value"])
        return f"Switched from {titles.get(current, current)} to {wanted['title']}, from the next request on"
