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
SINGLE = {"birth", "death", "burial", "christening", "baptism", "cremation",
          # compared within one family, so once there too
          "marriage", "divorce", "engagement", "annulment"}
#: Event types that belong to a couple. They are compared family to family,
#: through the matched spouse, never on the person.
FAMILY_TYPES = {"marriage", "divorce", "engagement", "marriage_bann",
                "marriage_contract", "marriage_license", "marriage_settlement",
                "annulment", "divorce_filed"}


#: Types two hosts record for the same fact. Ancestry writes a church
#: christening as BAPM and a census entry as RESI, where MyHeritage keeps CHR
#: and CENS; aligned under one key, each is compared rather than reported
#: missing.
EQUIVALENT = {"christening": "baptism", "census": "residence"}


#: Types that say nothing without a place: a residence or census entry with
#: only a date is not worth adding.
PLACE_REQUIRED = {"residence"}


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
    if qual == "ABT" and not end and om[1] == start[:4] == start:
        return False      # `ABT 1850` and `1850` say the same thing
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
            "description": ev.description or ev.note, "line": ev.line}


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
        return 4 if dates.meaning(m.date_raw) == dates.meaning(o.date_raw) else 3
    if _same_place(m.place_raw or m.place, o.place_raw or o.place):
        return 2
    md, od = summary(m)["description"], summary(o)["description"]
    if md and namekey.norm(md) == namekey.norm(od):
        return 1
    return 0


def _align(mevs: list, oevs: list, etype: str) -> list:
    """[(main event | None, other event)], best-evidence pairs first.

    For a once-only type (birth, baptism, ...) an other event left over when
    the main tree already holds that fact is an alternate record of it, not a
    missing event, and is dropped; with nothing scored, the first free main
    event stands in.
    """
    ranked = sorted(((_pair_score(m, o), -i, -k, i, k)
                     for i, o in enumerate(oevs) for k, m in enumerate(mevs)),
                    reverse=True)
    pair_of: dict = {}
    used: set = set()
    for score, _, _, i, k in ranked:
        if score > 0 and i not in pair_of and k not in used:
            pair_of[i] = k
            used.add(k)
    out = []
    for i, o in enumerate(oevs):
        if i in pair_of:
            out.append((mevs[pair_of[i]], o))
            continue
        if etype in SINGLE and mevs:
            free = [k for k in range(len(mevs)) if k not in used]
            if free:
                used.add(free[0])
                out.append((mevs[free[0]], o))
            continue
        out.append((None, o))
    return out


def _compare_events(m, o, etype: str, who: str) -> list:
    if m is None:
        if not _has_content(o):
            return []
        if EQUIVALENT.get(etype, etype) in PLACE_REQUIRED and not _place_parts(summary(o)["place"]):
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
    if _dates_overlap(sm["date"], so["date"]) is False:
        return found      # a different record of the fact: a conflict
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
        out.setdefault(EQUIVALENT.get(ev.event_type, ev.event_type), []).append(ev)
    return out


def _diff(mevs: list, oevs: list, who: str) -> list:
    mt, ot = _by_type(mevs), _by_type(oevs)
    found = []
    for etype, olist in ot.items():
        for m, o in _align(mt.get(etype, []), olist, etype):
            found.extend(_compare_events(m, o, o.event_type, who))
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


# -- links and missing people ------------------------------------------------

def _parents(tree, xref: str) -> set:
    """Every parent link, whatever the pedigree (birth, step, adopted)."""
    out = set()
    for f in tree.individuals[xref].famc:
        fam = tree.families.get(f)
        if fam is not None:
            out |= {x for x in (fam.husband, fam.wife) if x}
    return out


def _spouses(tree, xref: str) -> set:
    out = set()
    for f in tree.individuals[xref].fams:
        fam = tree.families.get(f)
        if fam is not None:
            out |= {x for x in (fam.husband, fam.wife) if x and x != xref}
    return out


def _name(tree, xref: str) -> str:
    return tree.individuals[xref].name or f"@{xref}@"


def link_gaps(main, other, matching) -> list:
    """Parent and spouse links the other file has between two matched people."""
    found = []
    for o, match in matching.matches.items():
        m = match.main
        orel = compare.relatives(other, o)
        for role in ("father", "mother", "spouse"):
            have = _spouses(main, m) if role == "spouse" else _parents(main, m)
            for r in orel[role]:
                if r not in matching.matches:
                    continue
                mr = matching.matches[r].main
                if mr in have or (role == "spouse" and mr < m):
                    continue
                found.append(Gap(
                    MISSING_LINK, role, {}, {},
                    f"add {_name(main, mr)} (main @{mr}@) as {role} of "
                    f"{_name(main, m)} (main @{m}@)", m))
    return found


@dataclass
class MissingPerson:
    xref: str
    name: str
    birth: dict = field(default_factory=dict)
    death: dict = field(default_factory=dict)
    relations: list = field(default_factory=list)
    events: list = field(default_factory=list)
    attached: bool = False   #: has a relative who is in the main tree


_WORDS = {
    # role of the relative R -> what the missing person P is to R, by P's sex
    "father": {"M": "son", "F": "daughter", "": "child"},
    "mother": {"M": "son", "F": "daughter", "": "child"},
    "child": {"M": "father", "F": "mother", "": "parent"},
    "spouse": {"M": "husband", "F": "wife", "": "spouse"},
}


def _first(ind, *types) -> dict:
    for t in types:
        for ev in ind.events:
            if ev.event_type == t and _has_content(ev):
                return summary(ev)
    return {}


def missing_people(main, other, matching) -> list:
    """The people of `other` with no counterpart, and where they attach."""
    missing = set(matching.missing)

    def label(r: str) -> tuple:
        if r in matching.matches:
            mr = matching.matches[r].main
            return f"{_name(main, mr)} (main @{mr}@)", True
        if r in missing:
            return f"{_name(other, r)} (missing @{r}@)", False
        return f"{_name(other, r)} (other @{r}@, to confirm)", False

    out = []
    for x in matching.missing:
        ind = other.individuals[x]
        sex = (ind.sex or "").upper()[:1]
        sex = sex if sex in ("M", "F") else ""
        p = MissingPerson(x, ind.name or "(no name)",
                          _first(ind, "birth", "christening", "baptism"),
                          _first(ind, "death", "burial", "cremation"))
        rel = compare.relatives(other, x)
        for role in ("father", "mother", "spouse", "child"):
            for r in rel[role]:
                text, attached = label(r)
                p.relations.append(f"{_WORDS[role][sex]} of {text}")
                p.attached = p.attached or attached
        for f in ind.fams:
            fam = other.families.get(f)
            if fam is None:
                continue
            spouse = next((s for s in (fam.husband, fam.wife) if s and s != x), "")
            with_ = label(spouse)[0] if spouse else ""
            for ev in family_events(other, fam):
                if _has_content(ev):
                    p.events.append({"event": ev.event_type, "with": with_, **summary(ev)})
        out.append(p)

    def key(p):
        given, surnames = namekey.person_names(other.individuals[p.xref])
        return (not p.attached, namekey.norm(surnames[0] if surnames else ""),
                namekey.norm(given))
    return sorted(out, key=key)
