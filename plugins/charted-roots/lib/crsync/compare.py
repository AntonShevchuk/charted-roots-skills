"""Match people between a main GEDCOM and another one that shares no IDs.

Ancestry and MyHeritage number their records independently, so a person can
only be recognised by name, dates and family. Matching runs in three passes:

1. **Seed.** Pairs whose names agree strongly, whose birth or death dates are
   both present and compatible, and which are each other's clear best.
2. **Propagate.** From every match, pair the unmatched parents, spouses and
   children role by role. The family position is evidence, so names may agree
   less: that is how a woman under her married surname in one file meets her
   maiden surname in the other, and how two same-name relatives are told
   apart.
3. **Leftovers.** Anyone still unmatched with a plausible candidate goes to
   the user to confirm; the rest are missing from the main tree.

Precision over recall: a false match turns into confident fix lines on the
wrong person, so ties and weak evidence are never accepted automatically.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from . import dates, namekey

#: A seed needs names this alike (see `namekey.name_score`). High: a seed has
#: nothing but name and dates to stand on.
SEED_NAME = 0.85
#: Through family, names may agree this little. A maiden/married surname pair
#: with the same given name scores about 0.6.
PROPAGATE_NAME = 0.6
#: Below this nobody is even offered as a candidate to confirm.
CONFIRM_NAME = 0.75
#: The best candidate must beat the runner-up by this much, or it is a tie.
MARGIN = 0.05
#: A seed needs one date that is this narrow on both sides (in days).
#: `BEF`/`AFT` are open-ended and `ABT` spans 20 years: those can agree with
#: a namesake a generation away, so they only support family propagation.
SEED_SPAN_DAYS = 366 * 3
#: Years either side added to every date's bounds: trees often disagree by a
#: year when one of them derived the birth from an age, and a christening
#: stands in for a missing birth.
TOLERANCE_YEARS = 1

ROLES = ("father", "mother", "spouse", "child")
#: Roles where a woman may carry her maiden surname in one file and her
#: married one in the other, so a surname mismatch is no evidence against.
SURNAME_FREE_ROLES = ("mother", "spouse")


@dataclass
class Match:
    main: str
    other: str
    confidence: str      #: high | medium | low
    score: float
    reason: str


@dataclass
class Candidate:
    other: str
    options: list = field(default_factory=list)   #: Match, best first


@dataclass
class Matching:
    matches: dict = field(default_factory=dict)   #: other xref -> Match
    confirm: list = field(default_factory=list)   #: Candidate
    missing: list = field(default_factory=list)   #: other xrefs
    by_main: dict = field(default_factory=dict)   #: main xref -> other xref


# -- people -----------------------------------------------------------------

def _first_date(ind, *types) -> str:
    for t in types:
        for ev in ind.events:
            if ev.event_type == t and ev.date_raw:
                return ev.date_raw
    return ""


def life(ind) -> tuple[str, str]:
    """Raw birth and death dates, falling back to christening and burial."""
    return (_first_date(ind, "birth", "christening", "baptism"),
            _first_date(ind, "death", "burial", "cremation"))


def relatives(tree, xref: str) -> dict:
    """Birth family links of one person: father, mother, spouse, child."""
    out = {r: [] for r in ROLES}
    ind = tree.individuals.get(xref)
    if ind is None:
        return out
    for f in ind.famc:
        fam = tree.families.get(f)
        if fam is None:
            continue
        if fam.husband in tree.individuals and fam.relation(xref, "HUSB") == "birth":
            out["father"].append(fam.husband)
        if fam.wife in tree.individuals and fam.relation(xref, "WIFE") == "birth":
            out["mother"].append(fam.wife)
    for f in ind.fams:
        fam = tree.families.get(f)
        if fam is None:
            continue
        for spouse in (fam.husband, fam.wife):
            if (spouse in tree.individuals and spouse != xref
                    and spouse not in out["spouse"]):
                out["spouse"].append(spouse)
        for child in fam.children:
            tag = "HUSB" if fam.husband == xref else "WIFE"
            if (child in tree.individuals and fam.relation(child, tag) == "birth"
                    and child not in out["child"]):
                out["child"].append(child)
    return out


def _span(raw: str) -> tuple | None:
    lo, hi = dates.bounds(raw) if raw else (None, None)
    if lo is None and hi is None:
        return None
    pad = datetime.timedelta(days=366 * TOLERANCE_YEARS)
    lo = (datetime.date.fromisoformat(lo) - pad) if lo else datetime.date.min
    hi = (datetime.date.fromisoformat(hi) + pad) if hi else datetime.date.max
    return lo, hi


def _narrow(raw: str) -> bool:
    lo, hi = dates.bounds(raw) if raw else (None, None)
    if lo is None or hi is None:
        return False
    span = datetime.date.fromisoformat(hi) - datetime.date.fromisoformat(lo)
    return span.days <= SEED_SPAN_DAYS


@dataclass
class _P:
    xref: str
    given: str
    surnames: list
    sex: str
    spans: tuple         #: (birth span | None, death span | None)
    keys: set
    narrow: tuple = (False, False)   #: birth, death narrow enough to seed


def _keys(given: str, surnames: list) -> set:
    out = set()
    for s in surnames:
        for v in namekey.variants(s):
            v = namekey._strip_particles(v).replace(" ", "")
            if v:
                out.add("s" + v[:3])
    for v in namekey.variants(given):
        if v.split():
            out.add("g" + v.split()[0][:3])
    return out


def _people(tree) -> dict:
    out = {}
    for xref, ind in tree.individuals.items():
        given, surnames = namekey.person_names(ind)
        b, d = life(ind)
        out[xref] = _P(xref, given, surnames, (ind.sex or "").upper()[:1],
                       (_span(b), _span(d)), _keys(given, surnames),
                       (_narrow(b), _narrow(d)))
    return out


def _dates_state(a: _P, b: _P) -> str:
    """`agree`, `none` (nothing comparable) or `clash`."""
    agree = False
    for sa, sb in zip(a.spans, b.spans):
        if sa is None or sb is None:
            continue
        if sa[0] > sb[1] or sb[0] > sa[1]:
            return "clash"
        agree = True
    return "agree" if agree else "none"


def _seedable(a: _P, b: _P) -> bool:
    """Dates agree, and one of them is narrow on both sides."""
    return _dates_state(a, b) == "agree" and any(
        na and nb for na, nb in zip(a.narrow, b.narrow))


def _compatible(a: _P, b: _P) -> bool:
    if a.sex in ("M", "F") and b.sex in ("M", "F") and a.sex != b.sex:
        return False
    return _dates_state(a, b) != "clash"


# -- matching ----------------------------------------------------------------

class _Matcher:
    def __init__(self, main, other):
        self.main, self.other = main, other
        self.mp, self.op = _people(main), _people(other)
        self.index: dict = {}
        for p in self.mp.values():
            for k in p.keys:
                self.index.setdefault(k, set()).add(p.xref)
        self._scores: dict = {}
        self.result = Matching()

    def score(self, m: str, o: str) -> float:
        key = (m, o)
        if key not in self._scores:
            a, b = self.mp[m], self.op[o]
            self._scores[key] = (namekey.name_score(a.given, a.surnames, b.given, b.surnames)
                                 if _compatible(a, b) else -1.0)
        return self._scores[key]

    def role_score(self, m: str, o: str, role: str) -> float:
        s = self.score(m, o)
        a, b = self.mp[m], self.op[o]
        if s < 0 or role not in SURNAME_FREE_ROLES or "M" in (a.sex, b.sex):
            return s
        neutral = (namekey.SURNAME_WEIGHT * namekey.NO_SURNAME
                   + (1 - namekey.SURNAME_WEIGHT) * namekey.given_score(a.given, b.given))
        return max(s, neutral)

    def candidates(self, o: str) -> set:
        out = set()
        for k in self.op[o].keys:
            out |= self.index.get(k, set())
        return out

    def accept(self, m: str, o: str, confidence: str, score: float, reason: str):
        self.result.matches[o] = Match(m, o, confidence, round(score, 3), reason)
        self.result.by_main[m] = o

    def free_main(self, m: str) -> bool:
        return m not in self.result.by_main

    # pass 1
    def seed(self):
        best_for_o: dict = {}
        best_for_m: dict = {}
        for o in self.op:
            for m in self.candidates(o):
                s = self.score(m, o)
                if s < 0 or not _seedable(self.mp[m], self.op[o]):
                    continue
                best_for_o.setdefault(o, []).append((s, m))
                best_for_m.setdefault(m, []).append((s, o))
        for o, lst in best_for_o.items():
            lst.sort(reverse=True)
            s, m = lst[0]
            if s < SEED_NAME or (len(lst) > 1 and lst[1][0] > s - MARGIN):
                continue
            mlst = sorted(best_for_m[m], reverse=True)
            if mlst[0][1] != o or (len(mlst) > 1 and mlst[1][0] > s - MARGIN):
                continue
            self.accept(m, o, "high", s, "name and dates")

    # pass 2
    def propagate(self):
        changed = True
        while changed:
            changed = False
            for o, match in list(self.result.matches.items()):
                mrel = relatives(self.main, match.main)
                orel = relatives(self.other, o)
                for role in ROLES:
                    if self._pair_role(mrel[role], orel[role], role):
                        changed = True

    def _pair_role(self, mains: list, others: list, role: str) -> bool:
        mains = [m for m in mains if m in self.mp and self.free_main(m)]
        others = [o for o in others if o in self.op and o not in self.result.matches]
        changed = False
        for o in others:
            ranked = sorted(((self.role_score(m, o, role), m) for m in mains), reverse=True)
            if not ranked or ranked[0][0] < PROPAGATE_NAME:
                continue
            s, m = ranked[0]
            if len(ranked) > 1 and ranked[1][0] > s - MARGIN:
                continue
            # mutual: no other unmatched `o` in this role prefers `m` as much
            rivals = [self.role_score(m, o2, role) for o2 in others
                      if o2 != o and o2 not in self.result.matches]
            if any(r > s - MARGIN for r in rivals):
                continue
            state = _dates_state(self.mp[m], self.op[o])
            self.accept(m, o, "high" if state == "agree" else "medium", s,
                        f"{role} of a matched person")
            mains.remove(m)
            changed = True
        return changed

    # pass 3
    def leftovers(self):
        for o in self.op:
            if o in self.result.matches:
                continue
            ranked = sorted(((self.score(m, o), m) for m in self.candidates(o)
                             if self.free_main(m)), reverse=True)
            ranked = [(s, m) for s, m in ranked if s >= CONFIRM_NAME][:3]
            if not ranked:
                self.result.missing.append(o)
                continue
            options = []
            for s, m in ranked:
                state = _dates_state(self.mp[m], self.op[o])
                why = "name; dates agree" if state == "agree" else "name only; no dates to compare"
                options.append(Match(m, o, "low", round(s, 3), why))
            self.result.confirm.append(Candidate(o, options))


def match(main, other) -> Matching:
    """Match every person of `other` to `main`, or say why not."""
    mt = _Matcher(main, other)
    mt.seed()
    mt.propagate()
    mt.leftovers()
    return mt.result
