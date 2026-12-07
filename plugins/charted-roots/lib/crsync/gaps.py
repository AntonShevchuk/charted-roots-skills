"""What the main tree lacks, for people matched by `compare`.

For a matched pair, every event of the other file is aligned with the main
file's events of the same type, and each difference the main tree should take
over becomes a `Gap`: an event that is missing, or one with no date, no place,
no description, an approximate date or a less specific place. Values that
merely *disagree* are not reported -- deciding between two trees is the
user's research, not a gap.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import compare, dates, namekey

MISSING_EVENT = "missing_event"
MISSING_DATE = "missing_date"
MISSING_PLACE = "missing_place"
LESS_PRECISE_PLACE = "less_precise_place"
MISSING_DESCRIPTION = "missing_description"
APPROXIMATE_DATE = "approximate_date"
MISSING_LINK = "missing_link"

#: Event types a person has once; they pair without further evidence.
SINGLE = {"birth", "death", "burial", "christening", "baptism", "cremation"}
#: Event types that belong to a couple. They are compared family to family,
#: through the matched spouse, never on the person.
FAMILY_TYPES = {"marriage", "divorce", "engagement", "marriage_bann",
                "marriage_contract", "marriage_license", "marriage_settlement",
                "annulment", "divorce_filed"}


@dataclass
class Gap:
    kind: str
    event: str
    main: dict = field(default_factory=dict)
    other: dict = field(default_factory=dict)
    fix: str = ""
    who: str = ""


# -- values -------------------------------------------------------------------

def _place_parts(place: str) -> list:
    return [p for p in (namekey.norm(c) for c in (place or "").split(",")) if p]


def place_refines(main_place: str, other_place: str) -> bool:
    """`other_place` is `main_place` with more detail in front of it."""
    m, o = _place_parts(main_place), _place_parts(other_place)
    return bool(m) and len(m) < len(o) and o[-len(m):] == m


def _same_place(a: str, b: str) -> bool:
    pa, pb = _place_parts(a), _place_parts(b)
    return bool(pa) and (pa == pb or place_refines(a, b) or place_refines(b, a))


def more_precise(main_raw: str, other_raw: str) -> bool:
    """The main date is approximate and the other one pins it down.

    Approximate: a qualifier (ABT, EST, CAL, BEF, AFT), a range, or only a
    month or a year. The other date must be a single unqualified date, finer
    than the main one, and inside the main date's bounds -- outside them it
    is a conflict, which is not a gap.
    """
    mm, om = dates.meaning(main_raw), dates.meaning(other_raw)
    if mm is None or om is None or om[0] or om[2]:
        return False
    qual, start, end = mm
    if not (qual or end) and len(om[1]) <= len(start):
        return False
    if not (qual or end or len(start) < 10):
        return False
    lo, hi = dates.bounds(main_raw)
    olo, ohi = dates.bounds(other_raw)
    if olo is None or ohi is None:
        return False
    return (lo is None or lo <= olo) and (hi is None or ohi <= hi)


def _dates_overlap(a: str, b: str) -> bool | None:
    """True / False when both are readable dates; None otherwise."""
    sa, sb = compare._span(a), compare._span(b)
    if sa is None or sb is None:
        return None
    return not (sa[0] > sb[1] or sb[0] > sa[1])


def summary(ev) -> dict:
    return {"date": ev.date_raw, "place": ev.place_raw or ev.place,
            "description": ev.description, "line": ev.line}


def _has_content(ev) -> bool:
    s = summary(ev)
    return bool(s["date"] or s["place"] or s["description"])


def describe(ev) -> str:
    s = summary(ev)
    return ", ".join(v for v in (s["date"], s["place"], s["description"]) if v)


# -- alignment ------------------------------------------------------------------

def _pair_score(m, o) -> int:
    overlap = _dates_overlap(m.date_raw, o.date_raw)
    if overlap is False:
        return 0
    if overlap:
        return 3
    if _same_place(m.place_raw or m.place, o.place_raw or o.place):
        return 2
    if m.description and namekey.norm(m.description) == namekey.norm(o.description):
        return 1
    return 0


def _align(mevs: list, oevs: list, etype: str) -> list:
    """[(main event | None, other event)] for every other event."""
    free = list(mevs)
    out = []
    for i, o in enumerate(oevs):
        if etype in SINGLE and i == 0 and free:
            out.append((free.pop(0), o))
            continue
        ranked = sorted(((_pair_score(m, o), -k, m) for k, m in enumerate(free)),
                        key=lambda t: (t[0], t[1]), reverse=True)
        if ranked and ranked[0][0] > 0:
            m = ranked[0][2]
            free.remove(m)
            out.append((m, o))
        else:
            out.append((None, o))
    return out


def _compare_events(m, o, etype: str, who: str) -> list:
    if m is None:
        if not _has_content(o):
            return []
        return [Gap(MISSING_EVENT, etype, {}, summary(o),
                    f"missing; other has {describe(o)}", who)]
    sm, so = summary(m), summary(o)
    found = []

    def gap(kind, fix):
        found.append(Gap(kind, etype, sm, so, fix, who))

    if not sm["date"] and so["date"]:
        gap(MISSING_DATE, f"add date {so['date']}")
    elif sm["date"] and so["date"] and more_precise(sm["date"], so["date"]):
        gap(APPROXIMATE_DATE, f"date {sm['date']} is approximate; other has {so['date']}")
    if not _place_parts(sm["place"]) and _place_parts(so["place"]):
        gap(MISSING_PLACE, f'add place "{so["place"]}"')
    elif place_refines(sm["place"], so["place"]):
        gap(LESS_PRECISE_PLACE,
            f'place "{sm["place"]}" is less specific; other has "{so["place"]}"')
    if not sm["description"] and so["description"]:
        gap(MISSING_DESCRIPTION, f'add description "{so["description"]}"')
    return found


def _by_type(events: list) -> dict:
    out: dict = {}
    for ev in events:
        if ev.folded or not ev.event_type:
            continue
        out.setdefault(ev.event_type, []).append(ev)
    return out


def _diff(mevs: list, oevs: list, who: str) -> list:
    mt, ot = _by_type(mevs), _by_type(oevs)
    found = []
    for etype, olist in ot.items():
        for m, o in _align(mt.get(etype, []), olist, etype):
            found.extend(_compare_events(m, o, etype, who))
    return found


def family_events(tree, fam) -> list:
    """A family's events, plus couple events written on a spouse.

    A spouse-level marriage the parser could not fold is counted here only
    when that spouse has a single family; with several it cannot be placed.
    """
    out = list(fam.events)
    for x in (fam.husband, fam.wife):
        ind = tree.individuals.get(x)
        if ind is not None and len(ind.fams) == 1:
            out += [e for e in ind.events
                    if e.event_type in FAMILY_TYPES and not e.folded]
    return out


def other_family(tree, o_xref: str, o_spouse: str):
    for f in tree.individuals[o_xref].fams:
        fam = tree.families.get(f)
        if fam is not None and o_spouse in (fam.husband, fam.wife):
            return fam
    return None


def person_gaps(main, other, m_xref: str, o_xref: str, matching) -> list:
    """Every Gap for one matched pair (family events land on the husband)."""
    mind, oind = main.individuals[m_xref], other.individuals[o_xref]
    found = _diff([e for e in mind.events if e.event_type not in FAMILY_TYPES],
                  [e for e in oind.events if e.event_type not in FAMILY_TYPES],
                  m_xref)
    for f in mind.fams:
        mfam = main.families.get(f)
        if mfam is None or mfam.husband != m_xref or not mfam.wife:
            continue
        o_spouse = matching.by_main.get(mfam.wife)
        ofam = other_family(other, o_xref, o_spouse) if o_spouse else None
        if ofam is None:
            continue
        found.extend(_diff(family_events(main, mfam), family_events(other, ofam), m_xref))
    return found
