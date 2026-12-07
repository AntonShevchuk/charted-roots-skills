"""Tiny GEDCOM builders for the compare tests. Every name is fictional."""

from __future__ import annotations

from crsync import gedcom

from .helpers import ged

HEAD = "0 HEAD\n1 SOUR TEST\n1 GEDC\n2 VERS 5.5.1\n1 CHAR UTF-8\n"


def indi(xref, name, sex="", birt=None, deat=None, famc=(), fams=(),
         alt=(), extra=()):
    """`birt` / `deat`: (date, place) or a date string."""
    lines = [f"0 @{xref}@ INDI", f"1 NAME {name}"]
    # Ancestry and MyHeritage both write GIVN / SURN under NAME.
    given, _, rest = name.partition("/")
    if given.strip():
        lines.append(f"2 GIVN {given.strip()}")
    if rest.split("/")[0].strip():
        lines.append(f"2 SURN {rest.split('/')[0].strip()}")
    lines += [f"1 NAME {a}" for a in alt]
    if sex:
        lines.append(f"1 SEX {sex}")
    for tag, ev in (("BIRT", birt), ("DEAT", deat)):
        if ev is None:
            continue
        date, place = (ev, "") if isinstance(ev, str) else ev
        lines.append(f"1 {tag}")
        if date:
            lines.append(f"2 DATE {date}")
        if place:
            lines.append(f"2 PLAC {place}")
    lines += list(extra)
    lines += [f"1 FAMC @{f}@" for f in famc]
    lines += [f"1 FAMS @{f}@" for f in fams]
    return "\n".join(lines) + "\n"


def fam(xref, husb="", wife="", children=(), extra=()):
    lines = [f"0 @{xref}@ FAM"]
    if husb:
        lines.append(f"1 HUSB @{husb}@")
    if wife:
        lines.append(f"1 WIFE @{wife}@")
    lines += [f"1 CHIL @{c}@" for c in children]
    lines += list(extra)
    return "\n".join(lines) + "\n"


def text(*records) -> str:
    return HEAD + "".join(records) + "0 TRLR\n"


def tree(*records):
    return gedcom.parse(ged(text(*records)), warn=lambda m: None)
