"""Name keys for matching one person across two GEDCOM files.

Two trees of the same family spell names differently: diacritics,
`ß`/`ss`, `von` kept or dropped, a misspelt surname, Cyrillic in one file and
Latin in the other. Nothing here decides a match; it only says how alike two
names are, as a number the matcher weighs together with dates and family.
"""

from __future__ import annotations

import difflib
import itertools
import re
import unicodedata

#: Ukrainian and Russian letters -> Latin. `г` and `и`/`й` have two common
#: romanisations (Ukrainian `h`/`y`, Russian `g`/`i`), so they are left as
#: placeholders here and expanded by `variants`.
_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "\x01", "ґ": "g", "д": "d", "е": "e",
    "є": "ye", "ё": "e", "ж": "zh", "з": "z", "и": "\x02", "і": "i", "ї": "yi",
    "й": "\x02", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p",
    "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e",
    "ю": "yu", "я": "ya", "'": "", "’": "", "ʼ": "",
}
_ALTERNATIVES = {"\x01": ("h", "g"), "\x02": ("y", "i")}

PARTICLES = {"von", "van", "de", "der", "zu", "den", "da"}

#: How much of the score the surname carries; the rest is the given name.
#: Even, because a woman's surname is the part most likely to differ between
#: trees (maiden vs married) while her given name rarely does.
SURNAME_WEIGHT = 0.5
#: Surname similarity used when one side has no surname at all: unknown, not
#: wrong, so it counts half rather than zero.
NO_SURNAME = 0.5

_NON_WORD = re.compile(r"[^\w\x01\x02]+")


def _base(text: str) -> str:
    s = (text or "").casefold().replace("ß", "ss")
    s = "".join(_CYR.get(ch, ch) for ch in s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = _NON_WORD.sub(" ", s).replace("_", " ")
    return " ".join(s.split())


def variants(text: str) -> set[str]:
    """Every romanisation of `text` (one unless it holds `г`, `и` or `й`)."""
    base = _base(text)
    marks = [m for m in _ALTERNATIVES if m in base]
    out = set()
    for choice in itertools.product(*(_ALTERNATIVES[m] for m in marks)):
        s = base
        for mark, rep in zip(marks, choice):
            s = s.replace(mark, rep)
        out.add(s)
    return out


def norm(text: str) -> str:
    """The primary comparison form: casefolded, Latin, no diacritics."""
    s = _base(text)
    for mark, (first, _) in _ALTERNATIVES.items():
        s = s.replace(mark, first)
    return s


def tokens(text: str) -> list[str]:
    return [t for t in norm(text).split() if t not in PARTICLES]


def _strip_particles(s: str) -> str:
    return " ".join(t for t in s.split() if t not in PARTICLES)


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def _surname_sim(sa: list[str], sb: list[str]) -> float:
    sa = [s for s in sa if s and s.strip()]
    sb = [s for s in sb if s and s.strip()]
    if not sa or not sb:
        return NO_SURNAME
    best = 0.0
    for a in sa:
        for b in sb:
            for va in variants(a):
                for vb in variants(b):
                    best = max(best, _ratio(_strip_particles(va), _strip_particles(vb)))
    return best


#: Two given-name tokens count as the same name at this similarity
#: (`Carolina` / `Caroline`, `Gertrudt` / `Gertrud`).
TOKEN_SAME = 0.8


def _common(ta: list, tb: list) -> int:
    """Tokens of `ta` that have a near-equal partner in `tb`, each used once."""
    free = list(tb)
    n = 0
    for a in ta:
        hit = next((b for b in free if a == b or _ratio(a, b) >= TOKEN_SAME), None)
        if hit is not None:
            free.remove(hit)
            n += 1
    return n


def given_score(ga: str, gb: str) -> float:
    """1.0 when one set of given names contains the other (`Anna` and
    `Anna Margarethe`); the share of shared names otherwise, so `Johann Adam`
    and `Johann Engelhardt` score 0.5 -- in German trees nearly everyone is
    Johann or Anna first, and the later names tell people apart."""
    best = 0.0
    for va in variants(ga):
        for vb in variants(gb):
            ta, tb = va.split(), vb.split()
            if not ta or not tb:
                continue
            n = _common(ta, tb)
            if n == min(len(ta), len(tb)):
                return 1.0
            best = max(best, n / max(len(ta), len(tb)) if n else 0.8 * _ratio(va, vb))
    return best


def name_score(given_a: str, surnames_a: list[str],
               given_b: str, surnames_b: list[str]) -> float:
    """0..1: how alike two names are, surname and given name weighed evenly."""
    return (SURNAME_WEIGHT * _surname_sim(surnames_a, surnames_b)
            + (1 - SURNAME_WEIGHT) * given_score(given_a, given_b))


def person_names(ind) -> tuple[str, list[str]]:
    """(given name, surname candidates) of a `gedcom.Individual`.

    Candidates are the primary surname plus the last word of every alternate
    name, so a married name in one file can meet a maiden name in the other.
    """
    surname = (ind.surname or "").strip()
    given = (ind.given or "").strip()
    if not given:
        name = (ind.name or "").strip()
        if surname and name.endswith(surname):
            name = name[: -len(surname)]
        given = name.strip()
    out = [surname] if surname else []
    for alt in ind.alt_names:
        words = alt.split()
        if words and words[-1] not in out and len(words) > 1:
            out.append(words[-1])
    return given, out
