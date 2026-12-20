#!/usr/bin/env python3
"""List what the main GEDCOM lacks, compared with other GEDCOM files.

Matches people between the main file (e.g. the Ancestry export) and each
other file (e.g. MyHeritage) by name, dates and family -- the files share no
IDs -- and reports, for the main tree:

* gaps: events missing, or missing a date, place or description, or with an
  approximate date or less specific place the other file improves on;
* links to add: parent and spouse links between people both trees hold;
* matches to confirm, each with the gaps it would bring;
* people missing from the main tree, and whom they attach to.

Nothing is ever written to a .ged.

    python3 <lib>/gedcom_compare.py --main FamilyTree.ged --other MyHeritage.ged
    python3 <lib>/gedcom_compare.py --other A.ged --other B.ged      several files
    python3 <lib>/gedcom_compare.py --other X.ged --json             machine-readable
    python3 <lib>/gedcom_compare.py --other X.ged --out report.md    also write a file
    python3 <lib>/gedcom_compare.py --other X.ged --min-confidence high

Exit codes: 0 nothing to add; 1 findings; 2 the run could not start (bad
flags, missing or unreadable GEDCOM).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict

from crsync import compare, gaps, gedcheck, gedcom

DEFAULT_MAIN = "FamilyTree.ged"
RANK = {"high": 2, "medium": 1, "low": 0}


def _life(tree, xref: str) -> str:
    b, d = compare.life(tree.individuals[xref])
    if b and d:
        return f"{b} – {d}"
    if b:
        return f"b. {b}"
    return f"d. {d}" if d else ""


def _demote(matching, min_confidence: str) -> None:
    """Move matches below `min_confidence` into the confirm list."""
    floor = RANK[min_confidence]
    for o, m in list(matching.matches.items()):
        if RANK[m.confidence] >= floor:
            continue
        del matching.matches[o]
        del matching.by_main[m.main]
        matching.confirm.append(compare.Candidate(o, [m]))


def compare_files(main, other_path: str, min_confidence: str) -> dict:
    """The report for one other file, as plain data (the JSON shape)."""
    other = gedcom.parse(other_path, warn=lambda m: None)
    matching = compare.match(main, other)
    _demote(matching, min_confidence)

    matches = []
    for o, m in matching.matches.items():
        found = gaps.person_gaps(main, other, m.main, o, matching)
        matches.append({"main": m.main, "other": o,
                        "main_name": main.individuals[m.main].name,
                        "other_name": other.individuals[o].name,
                        "life": _life(main, m.main), "confidence": m.confidence,
                        "score": m.score, "reason": m.reason,
                        "gaps": [asdict(g) for g in found]})
    matches.sort(key=lambda r: (r["main_name"].casefold(), r["main"]))

    confirm = []
    for c in matching.confirm:
        options = [{"main": opt.main, "main_name": main.individuals[opt.main].name,
                    "life": _life(main, opt.main), "confidence": opt.confidence,
                    "score": opt.score, "reason": opt.reason,
                    "gaps": [asdict(g) for g in
                             gaps.person_gaps(main, other, opt.main, c.other, matching)]}
                   for opt in c.options]
        confirm.append({"other": c.other, "other_name": other.individuals[c.other].name,
                        "life": _life(other, c.other), "options": options})
    confirm.sort(key=lambda r: (r["other_name"].casefold(), r["other"]))

    links = [asdict(g) for g in gaps.link_gaps(main, other, matching)]
    missing = [asdict(p) for p in gaps.missing_people(main, other, matching)]
    with_gaps = [r for r in matches if r["gaps"]]
    return {
        "file": other_path,
        "host": gedcheck.host_name(other),
        "exported": other.header.get("date") or "",
        "summary": {
            "matched": len(matches),
            "high": sum(r["confidence"] == "high" for r in matches),
            "medium": sum(r["confidence"] == "medium" for r in matches),
            "confirm": len(confirm),
            "missing": len(missing),
            "gaps": sum(len(r["gaps"]) for r in matches),
            "people_with_gaps": len(with_gaps),
            "links": len(links),
        },
        "matches": matches, "links": links, "confirm": confirm, "missing": missing,
    }


def _has_findings(rep: dict) -> bool:
    s = rep["summary"]
    return bool(s["gaps"] or s["links"] or s["confirm"] or s["missing"])


# -- Markdown ---------------------------------------------------------------

def _event_label(name: str) -> str:
    return name.replace("_", " ").capitalize()


#: Gap kind -> table flag: `-` main lacks the value, `≈` main is less exact,
#: `+` the whole event is missing from main.
FLAG = {"missing_event": "+", "missing_date": "-", "missing_place": "-",
        "missing_description": "-", "approximate_date": "≈",
        "less_precise_place": "≈"}
TABLE_HEAD = ["| Event | Date | Place | Description | Flag |",
              "|---|---|---|---|---|"]


def _cell(value) -> str:
    text = " ".join(str(value or "").split())
    return text.replace("|", "\\|") if text else "—"


def _gap_table(found: list) -> list:
    """Two rows per event: the main tree's values with the flags, then the
    other file's values."""
    blocks: dict = {}
    for g in found:
        key = (g["event"], (g.get("main") or {}).get("line"), g["other"].get("line"))
        blocks.setdefault(key, []).append(g)
    rows = list(TABLE_HEAD)
    for (event, _, _), gs in blocks.items():
        main, other = gs[0].get("main") or {}, gs[0]["other"]
        flags = " ".join(dict.fromkeys(FLAG[g["kind"]] for g in gs))
        rows.append(f"| {_event_label(event)} | {_cell(main.get('date'))} | "
                    f"{_cell(main.get('place'))} | {_cell(main.get('description'))} | {flags} |")
        rows.append(f"|  | {_cell(other.get('date'))} | {_cell(other.get('place'))} | "
                    f"{_cell(other.get('description'))} |  |")
    return rows


def _with_life(name: str, life: str) -> str:
    return f"{name} ({life})" if life else name


def _markdown_other(rep: dict, main_host: str) -> list:
    s = rep["summary"]
    out = [f"## Compared with: {rep['file']} ({rep['host']}, exported "
           f"{rep['exported'] or 'unknown'})", "",
           f"Summary: {s['matched']} matched ({s['high']} high, {s['medium']} medium), "
           f"{s['confirm']} to confirm, {s['missing']} missing; {s['gaps']} gaps for "
           f"{s['people_with_gaps']} people; {s['links']} links to add"]
    if not _has_findings(rep):
        return out + ["", "Nothing to add."]

    legend = (f"First row: {main_host} (main); second row: {rep['host']}. "
              "Flag: `-` value missing in main, `≈` main less exact, "
              "`+` event missing in main.")
    with_gaps = [r for r in rep["matches"] if r["gaps"]]
    if with_gaps:
        out += ["", "### Gaps to fill in the main tree", "", legend]
        for r in with_gaps:
            out += ["", f"#### {_with_life(r['main_name'], r['life'])}  main @{r['main']}@ "
                        f"↔ other @{r['other']}@  [{r['confidence']}]", ""]
            out += _gap_table(r["gaps"])
    if rep["links"]:
        out += ["", "### Links to add"]
        out += [f"- {g['fix']}" for g in rep["links"]]
    if rep["confirm"]:
        out += ["", "### Please confirm these matches", "", legend]
        for c in rep["confirm"]:
            for opt in c["options"]:
                out += ["", f"- main {_with_life(opt['main_name'], opt['life'])} @{opt['main']}@ "
                            f"?= other {_with_life(c['other_name'], c['life'])} @{c['other']}@ "
                            f"— {opt['reason']} (name {opt['score']:.2f}, {opt['confidence']})"]
                if opt["gaps"]:
                    out += ["", "If same:", ""] + _gap_table(opt["gaps"])
    if rep["missing"]:
        out += ["", "### People missing from the main tree"]
        shown_header = False
        for p in rep["missing"]:
            if not p["attached"] and not shown_header:
                out += ["", "Not connected to anyone in the main tree:"]
                shown_header = True
            b, d = p["birth"].get("date", ""), p["death"].get("date", "")
            life = f"{b} – {d}" if b and d else (f"b. {b}" if b else (f"d. {d}" if d else ""))
            line = f"- {_with_life(p['name'], life)} @{p['xref']}@"
            if p["relations"]:
                line += " — " + "; ".join(p["relations"])
            out.append(line)
            for label, ev in (("Birth", p["birth"]), ("Death", p["death"])):
                if ev.get("place"):
                    out.append(f"  - {label}: {_describe(ev)}")
            for ev in p["events"]:
                who = f" with {ev['with']}" if ev["with"] else ""
                out.append(f"  - {_event_label(ev['event'])}{who}: {_describe(ev)}")
    return out


def _describe(ev: dict) -> str:
    return ", ".join(v for v in (ev.get("date"), ev.get("place"), ev.get("description")) if v)


def to_markdown(data: dict) -> str:
    main = data["main"]
    lines = [f"# Main: {main['file']} ({main['host']}, exported {main['exported'] or 'unknown'})"]
    for rep in data["others"]:
        lines += [""] + _markdown_other(rep, main["host"])
    return "\n".join(lines)


# -- entry point ------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="List what the main GEDCOM lacks compared with other GEDCOMs; "
                    "never writes them.")
    ap.add_argument("--main", default=DEFAULT_MAIN,
                    help=f"the main GEDCOM (default {DEFAULT_MAIN})")
    ap.add_argument("--other", action="append", default=[], metavar="FILE",
                    help="another GEDCOM to compare with (repeatable, required)")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--out", metavar="FILE", help="also write the report to FILE")
    ap.add_argument("--min-confidence", choices=("high", "medium"), default="medium",
                    help="weakest match whose gaps are reported directly (default medium); "
                         "weaker matches go to the confirm list")
    args = ap.parse_args(argv)

    if not args.other:
        print("Give at least one --other FILE", file=sys.stderr)
        return 2
    for path in [args.main] + args.other:
        if not os.path.isfile(path):
            print(f"No GEDCOM at {path}", file=sys.stderr)
            return 2
    try:
        main_tree = gedcom.parse(args.main, warn=lambda m: None)
        data = {"main": {"file": args.main, "host": gedcheck.host_name(main_tree),
                         "exported": main_tree.header.get("date") or ""},
                "others": [compare_files(main_tree, o, args.min_confidence)
                           for o in args.other]}
    except (OSError, UnicodeDecodeError) as exc:
        print(f"GEDCOM unreadable: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:     # a bug must not read as "findings" (exit 1)
        print(f"Comparison failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    text = (json.dumps(data, ensure_ascii=False, indent=2) if args.json
            else to_markdown(data))
    print(text)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError as exc:
            print(f"Cannot write {args.out}: {exc}", file=sys.stderr)
            return 2
    return 1 if any(_has_findings(r) for r in data["others"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
