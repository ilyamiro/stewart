import functools
import logging
import re
from dataclasses import dataclass
from typing import List, Dict, Optional, Any, Set, Tuple, Callable

import pymorphy3

log = logging.getLogger("API: commands")

CONNECTORS = {
    "and", "then", "also", "after", "that", "please", "now", "so",
    "и", "потом", "затем", "также", "пожалуйста", "сейчас", "давай", "чтобы"
}

# Connectors that stay between the words an action is given, for they change what those mean ("five *and* ten").
JOINING = {"and", "и"}

COMMON_NOISE = {
    "right", "now", "the", "a", "an", "please", "just", "for",
    "thank", "you", "so", "much", "thanks", "very",
    "сейчас", "прямо", "пожалуйста", "спасибо", "большое"
}

# Words that add nothing to a command they are said with ("сделай мне чуть потише"); filler() also knows the Russian
# ones by their part of speech. Others may change what is meant, see Manager.understood().
FILLERS = CONNECTORS | COMMON_NOISE | {
    "to", "by", "at", "on", "in", "of", "i", "me", "my", "you", "your", "we", "us", "our", "it", "its", "this", "that",
    "is", "am", "are", "do", "does", "bit", "little", "slightly", "can", "could", "would", "will", "maybe",
    "it's", "that's", "i'm", "i'd", "i'll", "i've", "you're", "we're", "let's", "there's", "here's",
    "um", "uh", "hmm", "well", "ok", "okay", "hey", "hi", "hello", "yo", "listen", "great", "cool", "alright",
    "sure", "fine", "nice", "awesome", "perfect", "yeah", "yep", "sir", "buddy", "mate",
    # Their part of speech is also that of words that change the request ("завтра", "обратно", "если"): reactions
    # to the last answer and the like, said before getting to the point ("понял, а можешь открыть ...").
    "а", "ли", "так", "чуть", "немного", "теперь", "тогда", "привет", "хей", "слушай", "слышишь", "понял", "можешь",
    "ладно", "хорошо", "отлично", "понятно", "прикольно", "круто", "супер",
}

# English contractions whose base word is a command keyword ("what's the time" -> "what", "how's" -> "how").
_CONTRACTIONS = {
    "what's": "what", "how's": "how", "who's": "who", "where's": "where", "when's": "when", "why's": "why",
    "tomorrow's": "tomorrow", "today's": "today",
}

# Said shortly before a command, these mean it is not being requested.
NEGATIONS = {
    "not", "dont", "don", "don't", "doesn't", "doesnt", "didn't", "didnt", "won't", "wont",
    "can't", "cant", "cannot", "shouldn't", "wouldn't", "couldn't", "isn't", "aren't", "wasn't", "weren't",
    "never", "не", "ни",
}
NEGATION_REACH = 3

# Asking *about* an action ("как закрыть окно", "how to close window") must not run it unless the word is its keyword.
QUESTION_WORDS = {
    "как", "почему", "зачем", "отчего", "где", "куда", "откуда", "когда", "разве", "неужели",
    "how", "why", "where", "when",
}
QUESTION_REACH = 4

# Polite telling lead-ins ("скажи сколько осталось на таймере", "tell me what's the weather") allowed before commands
# that answer a question, without swallowing verbs before action commands ("скажи открой телеграм").
_TELLING_LEAD_INS = {"скажи", "скажите", "подскажи", "подскажите", "назови", "ответь", "tell"}
_QUERY_STARTERS = {
    "сколько", "какой", "какая", "какое", "какие", "который", "когда", "что", "как", "есть",
    "what", "which", "how", "when", "who", "where", "is", "are",
}

# Mid-utterance self-corrections ("открой ютуб, нет, телеграм", "open youtube, actually telegram").
_CORRECTION_SINGLE = {"нет", "точнее", "вернее", "отставить", "no", "nope", "actually", "nevermind"}
_CORRECTION_PAIRS = {("то", "есть"), ("не", "то"), ("ой", "нет"), ("wait", "no"), ("oh", "no"),
                     ("never", "mind"), ("i", "mean")}
_CANCEL_AFTER = {"не", "надо", "отмена", "забудь", "ничего", "never", "mind", "forget", "it", "cancel", "nope", "no", "нет"}

# Russian words said around a command without changing it, by part of speech: interjections, particles, prepositions
# and parenthetical words ("э", "ну", "же", "к", "короче"), and the pronouns of the speaker, the listener and what is
# pointed at, in any form ("мне", "тебя", "мою", "эту"). Hesitations ("эээ", "ммм", "umm") are not in the dictionary.
FILLER_PARTS = {"INTJ", "PRCL", "PREP"}
FILLER_PRONOUNS = {"я", "ты", "мы", "вы", "мой", "твой", "наш", "ваш", "свой", "этот"}
HESITATION = re.compile(r"э+м*|м+|х+м+|а+|о+|u+m+|u+h+|h+m+|e+r+m*|a+h+|o+h+")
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


def preposition(word: str) -> bool:
    """Whether a word is a Russian preposition: in a phrase it is not required, as another one may be said ("по блютузу")."""
    return bool(re.fullmatch("[а-яё]+", word)) and word not in MEANINGFUL and _morph.parse(word)[0].tag.POS == "PREP"


def pointing(word: str) -> bool:
    """
    Whether a word is a Russian pronoun that points at something instead of naming it ("это", "его", "эту"), and not
    one of the speaker or listener ("мне", "мою").
    """
    if word == "это":
        return True
    if not re.fullmatch("[а-яё]+", word) or word in MEANINGFUL:
        return False
    parse = _morph.parse(word)[0]
    return (parse.tag.POS == "NPRO" or "Apro" in parse.tag) and parse.normal_form not in FILLER_PRONOUNS - {"этот"}


# Shorter words are only matched as they are: too little of them is left to tell them apart.
MIN_INEXACT_LENGTH = 4

_PUNCT_TABLE = str.maketrans(
    ",.!?;:()[]{}\"'`~*¿¡",
    "                   "
)


def _fast_levenshtein(s1: str, s2: str, max_dist: int = 2) -> int:
    """Damerau-Levenshtein distance (adjacent transposition = 1) with early pruning past `max_dist`."""
    if s1 == s2:
        return 0
    l1, l2 = len(s1), len(s2)
    if abs(l1 - l2) > max_dist:
        return max_dist + 1
    if l1 > l2:
        s1, s2 = s2, s1
        l1, l2 = l2, l1
    prev2 = None
    prev = list(range(l1 + 1))
    curr = [0] * (l1 + 1)
    for j in range(1, l2 + 1):
        curr[0] = j
        ch2 = s2[j - 1]
        min_in_row = curr[0]
        for i in range(1, l1 + 1):
            cost = 0 if s1[i - 1] == ch2 else 1
            val = min(prev[i] + 1, curr[i - 1] + 1, prev[i - 1] + cost)
            if prev2 is not None and i > 1 and j > 1 and s1[i - 1] == s2[j - 2] and s1[i - 2] == ch2:
                val = min(val, prev2[i - 2] + 1)
            curr[i] = val
            if val < min_in_row:
                min_in_row = val
        if min_in_row > max_dist:
            return max_dist + 1
        prev2, prev, curr = prev, curr, [0] * (l1 + 1)
    return prev[l1]


class Command:
    def __init__(self, keywords: List[str], action: str, synonyms: Dict[str, List[str]] = None, responses: List = None,
                 parameters: Dict = None, continues: bool = False, equivalents: List = None, tts: bool = False,
                 exact: bool = False, quantity: bool = False, yields: bool = False, show: Dict = None,
                 plugin: Optional[str] = None, id: Optional[str] = None, repeatable: bool = False,
                 follow_up: bool = True, answers: bool = False, taken_over: bool = True):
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
        self.answers = answers  # it answers what is asked: a leading "скажи", "tell me" belongs to it
        self.tts = tts  # of a plugin written before actions returned app.Result: its action speaks for itself
        self.exact = exact  # no fuzzy word matches and no negation before it (shutdown and the like)
        self.quantity = quantity  # command accepts numbers, units, ordinals or durations in its context
        self.yields = yields  # only names what another command of its action is about, see Manager._without_yielding()
        self.show = show  # how the desktop app shows it, see api/shown.py
        self.plugin = plugin  # whose action it runs: `core` or a plugin's name; None for a command made in code
        self.id = id  # "<plugin>.<id in commands.yaml>", the same for all the phrases of one command
        self.repeatable = repeatable  # "ещё" right after it says it again (a relative change: louder, next track)
        self.follow_up = follow_up  # False: about the conversation itself (repeat, stop): no follow-up, not repeated
        self.taken_over = taken_over  # False: a request handler (the agent) is not offered a request it understands

        self._all_words_set = set(self.keywords)
        self._synonym_to_key_map = {}
        for kw, syns in self.synonyms.items():
            for syn in syns:
                self._all_words_set.add(syn)
                self._synonym_to_key_map[syn] = kw

        required = [kw for kw in self.keywords if not preposition(kw)] or self.keywords
        self._req_groups = [
            frozenset([kw] + self.synonyms.get(kw, []))
            for kw in required
        ]
        self._all_req_words = frozenset().union(*self._req_groups) if self._req_groups else frozenset()

    def copy(self, keywords):
        return Command(keywords, self.action, self.synonyms, self.responses, self.parameters, self.continues,
                       tts=self.tts, exact=self.exact, quantity=self.quantity, yields=self.yields,
                       show=self.show, plugin=self.plugin, id=self.id, repeatable=self.repeatable,
                       follow_up=self.follow_up, answers=self.answers, taken_over=self.taken_over)

    @property
    def action_key(self) -> str:
        """The name its action is registered by: `<plugin>.<action>`, or the action alone for a command made in code."""
        return f"{self.plugin}.{self.action}" if self.plugin else self.action


@dataclass
class Parsed:
    """What Manager.parse() found in a request."""
    tokens: list  # the words of the request (Token)
    matches: list  # match()'s
    commands: list  # (command, context, the part of the request it was said in, which the desktop app shows),
                    # in the order said, but those already run
    rest: list  # the tokens of what is left to do: without the ignored words and what was run early
    understood: bool  # whether the commands account for all of `rest`, see Manager.understood()
    unaccounted: list  # the words of `rest` they do not account for


class Token:
    __slots__ = ('text', 'clean', 'start_char', 'end_char', 'index')

    def __init__(self, text: str, clean: str, start_char: int, end_char: int, index: int):
        self.text = text
        self.clean = clean
        self.start_char = start_char
        self.end_char = end_char
        self.index = index


# What each command of a reading costs, so that one command for all the words ("turn down the brightness") is preferred to
# several that share them ("turn down" and "brightness"). It outweighs the differences in span and order.
COMMAND_COST = 200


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
        self.score = (k_len * 1000) - (self.span * 10) + (50 if in_order else 0) - fuzzy_penalty - COMMAND_COST


_VALIDATORS: Dict[str, Callable[[str, Optional[str]], bool]] = {}


def register_validator(action: str, validator: Callable[[str, Optional[str]], bool]):
    """Registers a payload predicate `validator(context, lang) -> bool` that gates `understood()` for `action`
    (`<plugin>.<action>`)."""
    _VALIDATORS[action] = validator


class Manager:
    """
    `stem` gives a word without its ending (utils/lang/<lang>.py). Words of one stem stand for each other in
    commands of several words, unless the command is `exact`.
    """
    def __init__(self, stem: Callable[[str], str] = lambda word: word, lang: Optional[str] = None,
                 validators: Optional[Dict[str, Callable[[str, Optional[str]], bool]]] = None):
        self.Command = Command
        self._stem = stem
        self.lang = lang
        self._validators = _VALIDATORS if validators is None else validators
        self.commands: List[Command] = []
        self._first_keywords = {}
        self._commands_by_first_kw = {}
        self._all_first_words = set()
        self._all_known_words: Set[str] = set()
        self._word_to_cmd_indices: Dict[str, List[int]] = {}
        self._fuzzy_word_cache: Dict[str, Optional[str]] = {}
        self._words_by_len: Dict[int, List[str]] = {}
        self._words_by_stem: Dict[str, Set[str]] = {}
        self._words_of_command: Dict[tuple, Set[str]] = {}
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
        self._words_of_command = {}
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
            self._words_of_command.setdefault(self._same_command(command), set()).update(
                form for word in command._all_req_words for form in (word, self._stem(word)))

        for word in self._all_known_words:
            self._words_by_len.setdefault(len(word), []).append(word)
            if len(word) >= MIN_INEXACT_LENGTH:
                self._words_by_stem.setdefault(self._stem(word), set()).add(word)

    @staticmethod
    def _same_command(command: Command) -> tuple:
        """What the phrases of one command share: the action and its parameters."""
        return command.action, repr(sorted(command.parameters.items()))

    def _of_command(self, command: Command, word: str) -> bool:
        """Whether `word`, or another form of it unless the command is exact, is in any phrase of `command`."""
        words = self._words_of_command.get(self._same_command(command), ())
        return word in words or (not command.exact and len(word) >= MIN_INEXACT_LENGTH and self._stem(word) in words)

    def _other_forms(self, word: str) -> Set[str]:
        """The known words that differ from `word` only in the ending ("свободный" for "свободной")."""
        if len(word) < MIN_INEXACT_LENGTH:
            return set()
        return self._words_by_stem.get(self._stem(word), set()) - {word}

    @staticmethod
    def _is_antonym_pair(w1: str, w2: str) -> bool:
        """Russian 'вкл-' (on) and 'выкл-' (off) differ by one letter and must never fuzzy-match each other."""
        return (w1.startswith("вкл") and w2.startswith("выкл")) or (w1.startswith("выкл") and w2.startswith("вкл"))

    def _closest_known_words(self, word: str) -> frozenset:
        if word in self._all_known_words:
            return frozenset((word,))
        if word in self._fuzzy_word_cache:
            return self._fuzzy_word_cache[word]
        w_len = len(word)
        if w_len < MIN_INEXACT_LENGTH:
            self._fuzzy_word_cache[word] = frozenset()
            return frozenset()
        max_dist = 1 if w_len <= 5 else 2
        best_words = []
        best_sim = 0.0
        for l in range(max(1, w_len - max_dist), w_len + max_dist + 1):
            for cand in self._words_by_len.get(l, []):
                if self._is_antonym_pair(word, cand):
                    continue
                dist = _fast_levenshtein(word, cand, max_dist=max_dist)
                if dist <= max_dist:
                    sim = 1.0 - (dist / max(w_len, l))
                    if sim >= 0.75:
                        if sim > best_sim:
                            best_sim = sim
                            best_words = [cand]
                        elif sim == best_sim:
                            best_words.append(cand)
        result = frozenset(best_words)
        self._fuzzy_word_cache[word] = result
        return result

    def _closest_known_word(self, word: str) -> Optional[str]:
        words = self._closest_known_words(word)
        return next(iter(words), None)

    def add(self, *commands: Command):
        """
        Add one or more Command instances to the manager.
        """
        changed = False
        for command in commands:
            if isinstance(command, Command):
                for cmd in self.commands[:]:
                    if cmd.keywords == command.keywords:
                        if cmd.id != command.id:
                            log.error(f"'{' '.join(cmd.keywords)}' is a phrase of both {cmd.id or cmd.action} and "
                                      f"{command.id or command.action}: the latter is kept")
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
        Adds the commands of a commands.yaml (`shared`: id -> action, show, parameters, answers, continues, exact and, for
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
                           answers=entry.get("answers", entry.get("tts", False)), tts=entry.get("tts", False),
                           continues=entry.get("continues", False),
                           exact=entry.get("exact", False), quantity=entry.get("quantity", False),
                           yields=entry.get("yields", False),
                           show=entry.get("show"), plugin=source or None, id=f"{source}.{cid}",
                           repeatable=entry.get("repeatable", False), follow_up=entry.get("follow_up", True),
                           taken_over=entry.get("taken_over", True))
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

    def get_all_vocabulary(self) -> Set[str]:
        return set(self._all_known_words)

    @staticmethod
    def _tokenize(request: str) -> List[Token]:
        tokens = []
        for m in re.finditer(r"[^\s,!?;:()[\]{}\"`~*.—–]+", request):
            raw = m.group(0)
            start = m.start()
            end = m.end()
            while raw and raw[0] in "'’":
                raw = raw[1:]
                start += 1
            while raw and raw[-1] in "'’":
                raw = raw[:-1]
                end -= 1
            if not raw:
                continue
            clean = raw.lower().replace("’", "'")
            tokens.append(Token(raw, clean, start, end, len(tokens)))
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
        tokens, selected = self._match_raw(request)
        if not tokens:
            return [], []

        corrected = self._resolve_correction(request, tokens, selected)
        if corrected is not None:
            return corrected

        selected = self._expand_conjunction(tokens, selected)
        return tokens, self._build_matches(tokens, self._whole_payload(tokens, selected))

    def _whole_payload(self, tokens: List[Token], selected: List[CandidateMatch]) -> List[CandidateMatch]:
        """
        Without the commands found in the free text of a `continues` command whose validator accepts only all of it:
        "calculate 2 to the power of 10" does not ask for the battery's "power".
        """
        for i, (match, context) in enumerate(self._build_matches(tokens, selected)[:-1]):
            if match.command.continues and not self._accepts(match.command, context):
                if self._accepts(match.command, " ".join(t.text for t in tokens[match.end + 1:])):
                    return selected[:i + 1]
        return selected

    def _match_raw(self, request: str) -> Tuple[List[Token], List[CandidateMatch]]:
        tokens = self._tokenize(request)
        if not tokens:
            return [], []

        clean_forms = [_CONTRACTIONS.get(t.clean, t.clean) for t in tokens]
        query_words = set(clean_forms)
        fuzzy_word_map = {}
        for w in query_words:
            if w not in self._all_known_words:
                closest = self._closest_known_words(w)
                if closest:
                    fuzzy_word_map[w] = closest

        other_forms = {w: self._other_forms(w) for w in query_words}

        all_query_words = query_words.union(*fuzzy_word_map.values(), *other_forms.values())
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
                for t, w in zip(tokens, clean_forms):
                    if w in group:
                        positions.append((t.index, 1))
                    elif w in fuzzy_word_map and not group.isdisjoint(fuzzy_word_map[w]):
                        positions.append((t.index, 0))
                    elif k_len > 1 and not group.isdisjoint(other_forms[w]):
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

        candidates = [c for c in candidates if self._is_allowed_candidate(c, tokens, request)]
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
        return tokens, self._without_yielding(tokens, selected)

    @staticmethod
    def _without_yielding(tokens: List[Token], selected: List[CandidateMatch]) -> List[CandidateMatch]:
        """
        Joins a command that `yields` to its neighbour of the same action, unless a connector or a correction stands
        between them: in "make the volume louder", "volume" is no command of its own.
        """
        result = []
        for match in selected:
            before = result[-1] if result else None
            if (before and before.command.action == match.command.action
                    and before.command.yields != match.command.yields
                    and not any(t.clean in CONNECTORS or t.clean in _CORRECTION_SINGLE
                                for t in tokens[before.end + 1:match.start])):
                kept = match if before.command.yields else before
                result[-1] = CandidateMatch(kept.command, before.start, match.end,
                                            before.matched_indices + match.matched_indices, kept.in_order,
                                            kept.k_len, kept.exact_count)
            else:
                result.append(match)
        return result

    def _build_matches(self, tokens: List[Token], selected: List[CandidateMatch]) -> List[Tuple[CandidateMatch, str]]:
        matches = []
        m = len(selected)
        for i, match in enumerate(selected):
            next_start = selected[i + 1].start if i + 1 < m else len(tokens)
            if i == 0:
                span_start = 0
            else:
                prev_split = self._split_between(tokens, selected[i - 1].end, match.start)
                span_start = prev_split + 1 if prev_split < match.start else match.start
            split = self._split_between(tokens, match.end, next_start) if i + 1 < m else next_start
            matches.append((match, self.context(
                match.command, tokens, match.end, split, i + 1 < m,
                span_start=span_start, matched_indices=match.matched_indices,
            )))
        return matches

    @staticmethod
    def _split_between(tokens: List[Token], end: int, next_start: int) -> int:
        """
        Where the tokens between two commands split: if a connector ("и", "and") is followed by words that
        precede the second command ("открой ютуб и через десять минут выключи компьютер"), stop the first
        command at the connector so the second gets its own leading modifier. `end`, `next_start` and the result are
        token indices, not positions in `tokens`, which may lack the wake words.
        """
        between = [t for t in tokens if end < t.index < next_start]
        for i, token in enumerate(between):
            if token.clean in ("и", "потом", "затем", "также", "and", "then", "also"):
                if any(t.clean not in CONNECTORS for t in between[i + 1:]):
                    return token.index
        return next_start

    @staticmethod
    def _is_allowed_candidate(match: CandidateMatch, tokens: List[Token], request: str) -> bool:
        if match.command.exact and match.exact_count != match.k_len:
            return False
        matched_set = set(match.matched_indices)
        # Reject negated commands unless the negation word is itself part of the command's matched keywords
        # (e.g. "не выключай экран" / "turn on do not disturb").
        neg_window = tokens[max(0, match.start - NEGATION_REACH):match.end + 1]
        if any(t.index not in matched_set and t.clean in NEGATIONS for t in neg_window):
            return False
        # Reject meta-questions about an action ("как закрыть окно", "how to close window") within the same clause.
        for idx in range(match.start - 1, max(-1, match.start - QUESTION_REACH - 1), -1):
            between = request[tokens[idx].end_char:tokens[idx + 1].start_char]
            if any(sep in between for sep in ",;.!?"):
                break
            w = _CONTRACTIONS.get(tokens[idx].clean, tokens[idx].clean)
            if idx not in matched_set and w in QUESTION_WORDS:
                return False
        return True

    def _resolve_correction(self, request: str, tokens: List[Token],
                            selected: List[CandidateMatch]) -> Optional[Tuple[List[Token], List[Tuple[CandidateMatch, str]]]]:
        """
        Handles mid-utterance self-corrections like "открой ютуб, нет, телеграм" or "выключи компьютер, ой, нет".
        Ignores markers at index 0 ("нет закрой окно") and markers inside a `continues` payload ("включи песню выхода нет").
        """
        if len(tokens) < 2:
            return None
        matched_indices = {idx for m in selected for idx in m.matched_indices}
        continues_start = min((m.end for m in selected if m.command.continues), default=None)

        marker = None  # (index, length) of the last valid mid-utterance correction marker
        i = 1
        while i < len(tokens):
            if continues_start is not None and i > continues_start:
                break
            if i + 1 < len(tokens) and (tokens[i].clean, tokens[i + 1].clean) in _CORRECTION_PAIRS:
                if i not in matched_indices and (i + 1) not in matched_indices:
                    marker = (i, 2)
                i += 2
                continue
            if tokens[i].clean in _CORRECTION_SINGLE and i not in matched_indices:
                marker = (i, 1)
            i += 1

        if marker is None:
            return None

        idx, length = marker
        after_tokens = tokens[idx + length:]
        if not after_tokens or all(t.clean in _CANCEL_AFTER or filler(t.clean) for t in after_tokens):
            return tokens, []

        after_text = request[after_tokens[0].start_char:]
        sub_tokens, sub_selected = self._match_raw(after_text)
        if sub_selected:
            return sub_tokens, self._build_matches(sub_tokens, sub_selected)

        # Short replacement like "открой ютуб, нет, телеграм" or "поставь таймер на пять, нет, на десять минут".
        before_matches = [m for m in selected if m.end < idx and not m.command.exact and not m.command.continues]
        if before_matches:
            prev = before_matches[-1].command
            prefixes = [" ".join(prev.keywords[:k]) for k in range(1, len(prev.keywords))]
            if prev.quantity:
                prefixes.append(" ".join(prev.keywords))
            for prefix in prefixes:
                combined = f"{prefix} {after_text}"
                c_tokens, c_selected = self._match_raw(combined)
                if not c_selected:
                    continue
                if any(m.command.exact for m in c_selected):
                    continue
                prefix_len = len(prefix.split())
                matched_after = {j for m in c_selected for j in m.matched_indices if j >= prefix_len}
                # Accept either a new command matching the replacement word(s), or a quantity update for the same command.
                if matched_after and all(j in matched_after or filler(c_tokens[j].clean) for j in range(prefix_len, len(c_tokens))):
                    return c_tokens, self._build_matches(c_tokens, c_selected)
                if prev.quantity and len(c_selected) == 1 and c_selected[0].command.action == prev.action:
                    return c_tokens, self._build_matches(c_tokens, c_selected)

        # User rejected what came before the marker, and what followed is not a voice command (e.g. goes to agent).
        return tokens, []

    def _expand_conjunction(self, tokens: List[Token], selected: List[CandidateMatch]) -> List[CandidateMatch]:
        """
        Expands shared-verb pairs like "открой ютуб и телеграм" -> [open_site(youtube), open_app(telegram)]
        when every non-filler word after the conjunction is matched by the reused verb.
        """
        if not selected:
            return selected
        last = selected[-1]
        if last.command.continues or last.command.exact or last.k_len < 2 or last.end + 2 >= len(tokens):
            return selected
        if tokens[last.end + 1].clean not in ("и", "and"):
            return selected
        tail = tokens[last.end + 2:]
        if not tail:
            return selected
        verb = last.command.keywords[0]
        combined = f"{verb} {' '.join(t.text for t in tail)}"
        c_tokens, c_selected = self._match_raw(combined)
        if len(c_selected) != 1 or c_selected[0].command.exact or c_selected[0].command.continues:
            return selected
        extra = c_selected[0]
        tail_matched = tuple(j - 1 + last.end + 2 for j in extra.matched_indices if j >= 1)
        if not tail_matched:
            return selected
        tail_matched_set = set(tail_matched)
        if not all(t.index in tail_matched_set or filler(t.clean) for t in tail):
            return selected
        synthetic = CandidateMatch(
            extra.command, min(tail_matched), max(tail_matched), tail_matched, True, extra.k_len, extra.exact_count
        )
        return [*selected, synthetic]

    @staticmethod
    def _is_exact_request(match: CandidateMatch, tokens: List[Token]) -> bool:
        before = tokens[max(0, match.start - NEGATION_REACH):match.end + 1]
        matched_set = set(match.matched_indices)
        return match.exact_count == match.k_len and not any(t.index not in matched_set and t.clean in NEGATIONS for t in before)

    def _accepts(self, command: Command, context: str, text: str = "") -> bool:
        validator = self._validators.get(command.action_key)
        if validator is None:
            return True
        return bool(validator(command=command, context=context, text=text or context, lang=self.lang))

    def _command_spans(self, tokens: List[Token], matches: List[Tuple[CandidateMatch, str]]) -> List[Tuple[int, int, str]]:
        """For each matched command, returns `(start_idx, end_idx, span_text)` bounded by adjacent commands/connectors."""
        total = max((t.index for t in tokens), default=-1) + 1
        spans = []
        for i, (match, _) in enumerate(matches):
            next_start = matches[i + 1][0].start if i + 1 < len(matches) else total
            if i == 0:
                start = 0
            else:
                split = self._split_between(tokens, matches[i - 1][0].end, match.start)
                start = split + 1 if split < match.start else match.start
            end = self._split_between(tokens, match.end, next_start) if i + 1 < len(matches) else next_start
            span_text = " ".join(t.text for t in tokens if start <= t.index < end)
            spans.append((start, end, span_text))
        return spans

    def understood(self, tokens: List[Token], matches: List[Tuple[CandidateMatch, str]], is_quantity) -> bool:
        """
        Whether the commands of match() account for everything said: what is left are fillers, typed quantities
        (`is_quantity(word, kind)`) and the free text of `continues` commands whose validator accepts it. Anything else
        ("open the files *where I wrote about physics*", "*don't* open telegram") means the request is not, or not
        only, those commands. A one-word command must have been said exactly.
        """
        if not matches or not all(match.k_len > 1 or match.exact_count for match, _ in matches):
            return False
        spans = self._command_spans(tokens, matches)
        if not all(self._accepts(match.command, context, span_text)
                   for (match, context), (_, _, span_text) in zip(matches, spans)):
            return False
        return not self.unaccounted(tokens, matches, is_quantity)

    @staticmethod
    def _accepts_telling_lead_in(cmd: Command) -> bool:
        """Whether `cmd` answers a question/query so leading 'скажи'/'подскажи'/'tell me' is harmless."""
        if not cmd.answers or cmd.exact or cmd.continues:
            return False
        return not cmd.quantity or (bool(cmd.keywords) and cmd.keywords[0] in _QUERY_STARTERS)

    def unaccounted(self, tokens: List[Token], matches: List[Tuple[CandidateMatch, str]], is_quantity) -> List[str]:
        """The words that keep the request from being understood(): all of them if no command was found."""
        explained = set()
        quantity_kinds: Dict[int, set] = {}
        total = max((t.index for t in tokens), default=-1) + 1
        spans = self._command_spans(tokens, matches)
        for i, ((match, context), (_, _, span_text)) in enumerate(zip(matches, spans)):
            if match.k_len == 1 and not match.exact_count:
                continue  # a one-word command said inexactly explains nothing
            explained.update(match.matched_indices)
            next_start = matches[i + 1][0].start if i + 1 < len(matches) else total
            prev_end = matches[i - 1][0].end + 1 if i > 0 else 0
            # A word of its other phrases: "переведи компьютер в спящий режим" of "переведи компьютер в сон"
            explained.update(t.index for t in tokens
                             if prev_end <= t.index < next_start and self._of_command(match.command, t.clean))
            if match.command.continues and self._accepts(match.command, context, span_text):
                explained.update(range(match.end + 1, next_start))
                explained.update(t.index for t in self.inner_payload(tokens, match.matched_indices))
            if match.command.quantity:
                for idx in range(prev_end, next_start):
                    quantity_kinds.setdefault(idx, set()).add(match.command.quantity)
        if matches and self._accepts_telling_lead_in(matches[0][0].command):
            lead_end = matches[0][0].start
            if all(t.clean in _TELLING_LEAD_INS or filler(t.clean) for t in tokens if t.index < lead_end):
                explained.update(t.index for t in tokens if t.index < lead_end)
        result = []
        for t in tokens:
            if t.index in explained or filler(t.clean):
                continue
            kinds = quantity_kinds.get(t.index)
            if kinds and any(is_quantity(t.clean, None if k is True else k) for k in kinds):
                continue
            result.append(t.clean)
        return result

    def parse(self, request: str, is_quantity, ignored=(), ran=()) -> "Parsed":
        """
        What `request` says, but the words `ignored` (the wake words) and the commands of `ran` already run early,
        (command, context) pairs: see Parsed. `is_quantity` is understood()'s.
        """
        tokens, matches = self.match(request)
        commands = [(match.command, context, self.said(request, tokens, start, end))
                    for (match, context), (start, end, _) in zip(matches, self._command_spans(tokens, matches))]
        left, run = list(matches), set()  # run: the words of the commands run early
        for command, context in ran:
            for i, (cmd, ctx, _) in enumerate(commands):
                if cmd is command:
                    if ctx != context:
                        log.warning(f"'{cmd.action}' ran early with context '{context}'; the full transcript gives '{ctx}'")
                    run.update(left[i][0].matched_indices)
                    del commands[i], left[i]
                    break
        rest = [t for t in tokens if t.clean not in ignored and t.index not in run
                and not (ran and (not left or t.index < left[0][0].start))]
        understood = bool(rest) and self.understood(rest, left, is_quantity)
        return Parsed(tokens, matches, commands, rest, understood, self.unaccounted(rest, left, is_quantity))

    @staticmethod
    def said(request: str, tokens: List[Token], start: int, next_start: int) -> str:
        """
        The part of `request` that belongs to a command matched from token `start`, up to the next command
        (at `next_start`); the first command (`start` 0) also gets the words before it.
        """
        first, last = tokens[start], tokens[next_start - 1]
        if (last.end_char <= len(request)
                and request[first.start_char:first.end_char] == first.text
                and request[last.start_char:last.end_char] == last.text):
            return request[first.start_char:last.end_char]
        return " ".join(t.text for t in tokens[start:next_start])

    @staticmethod
    def inner_payload(tokens: List[Token], matched_indices: Tuple[int, ...]) -> List[Token]:
        """
        The free text a `continues` command has between its keywords ("включи *металлику* на саундклауде"), without
        fillers. None if it points at something said before ("добавь *это* / *эту мысль* в дневник"): the command
        cannot know what.
        """
        if not matched_indices:
            return []
        matched = set(matched_indices)
        inner = [t for t in tokens if min(matched) < t.index < max(matched) and t.index not in matched]
        if any(pointing(t.clean) for t in inner):
            return []
        return [t for t in inner if t.clean not in CONNECTORS and not filler(t.clean)]

    @staticmethod
    def context(cmd: Command, tokens: List[Token], end: int, next_start: int, has_next: bool,
                span_start: Optional[int] = None, matched_indices: Tuple[int, ...] = ()) -> str:
        """
        The context of `cmd` matched up to token `end`: the words before the next command (at `next_start`), and any
        unmatched ones before them.
        """
        subsequent_words = [tokens[idx] for idx in range(end + 1, next_start)]

        if has_next:
            while subsequent_words and subsequent_words[-1].clean in CONNECTORS:
                subsequent_words.pop()

        if cmd.continues:
            while subsequent_words and subsequent_words[0].clean in CONNECTORS:
                subsequent_words.pop(0)
            payload_words = [t.text for t in Manager.inner_payload(tokens, matched_indices) + subsequent_words]
            return " ".join(payload_words).strip()

        def trimmed(words):
            words = [t for t in words if t.clean not in CONNECTORS or t.clean in JOINING]
            while words and words[0].clean in CONNECTORS:
                words.pop(0)
            while words and words[-1].clean in CONNECTORS:
                words.pop()
            return words

        filtered = trimmed(subsequent_words)
        clean_words = [t.clean for t in filtered]
        if not filtered or all(w in COMMON_NOISE for w in clean_words):
            return ""
        if span_start is not None:
            matched_set = set(matched_indices)
            earlier = trimmed([tokens[idx] for idx in range(span_start, end + 1)
                               if idx not in matched_set and tokens[idx].clean not in COMMON_NOISE])
            if earlier:
                filtered = earlier + filtered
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

