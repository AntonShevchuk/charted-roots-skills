#!/usr/bin/env python3
"""Fuzzy name search over machine-recognised text of a scan series.

Reads line-level handwriting or print recognition output (PAGE XML, ALTO,
JSON or TXT, one file per page) and ranks pages by the number of search terms
found. Each term may carry variants separated by "|":
`--term "Сидорчук|Сидорчик" --term "Марфа|Марѳа"`. Matching tolerates
recognition errors: pre-reform letters, Ukrainian forms, Latin look-alikes of
Cyrillic letters, a word broken onto the next line and adjectival surname
endings are all taken into account. A Latin-script term ("Wiese",
"Wiśniewski") is compared with the Latin form of the line (diacritics
stripped), a Cyrillic term with the Cyrillic form; to find both kinds of entry
give both spellings: `--term "Визе|Wiese"`.

The result is a list of pages to check against the image, not a reading of
the entry. No match does not prove the entry is absent: machine recognition
misses some words, rare surnames especially.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SUFFIXES = {".xml", ".json", ".txt"}
HYPHENS = ("-", "‐", "—", "–", "¬", "=")
LATIN_HOMOGLYPHS = str.maketrans({
    "a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у",
    "k": "к", "m": "м", "t": "т", "h": "н", "b": "в", "i": "и", "u": "и", "n": "п",
})
FOLD = (("ѣ", "е"), ("і", "и"), ("ї", "и"), ("є", "е"), ("ѳ", "ф"), ("ё", "е"),
        ("й", "и"), ("ґ", "г"), ("ы", "и"), ("ъ", ""), ("ь", ""))
ADJ_ENDING = re.compile(r"(ск|цк)(ии|ая|ого|аго|ои|ою|ую|ие|их|ими|ому|ее|еи|а|и|е|о)$")
LATIN_FOLD = (("ł", "l"), ("ß", "ss"), ("æ", "ae"), ("ø", "o"), ("œ", "oe"))
LATIN_ADJ_ENDING = re.compile(r"(sk|ck|dzk)(iego|iej|iemu|ich|imi|im|ie|i|a|y|o)$")


def normalize(text: str) -> str:
    """Сводит написание к сравнимому виду: строчные, без ъ/ь, ѣ→е, і→и и т. п."""
    text = unicodedata.normalize("NFKC", text).lower().translate(LATIN_HOMOGLYPHS)
    for old, new in FOLD:
        text = text.replace(old, new)
    return re.sub(r"[^а-я]", "", text)


def normalize_latin(text: str) -> str:
    """Latin form for comparison: lower case, no diacritics (ś→s, ü→u), ł→l, ß→ss."""
    text = unicodedata.normalize("NFKC", text).lower()
    for old, new in LATIN_FOLD:
        text = text.replace(old, new)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    # Keep other letters as boundaries: Wie Москва se must not become Wiese.
    # Non-decomposable Latin letters likewise remain distinct instead of disappearing.
    return "".join(c for c in text if c.isalpha())


def is_latin_term(text: str) -> bool:
    """The term is written in Latin script: more Latin letters than Cyrillic.

    A mixed Cyrillic reading containing only known Latin look-alikes keeps the
    Cyrillic path. A purely Latin term, such as Wiese, takes the Latin path;
    Unicode compatibility forms are folded before counting.
    """
    text = unicodedata.normalize("NFKC", text).lower()
    latin_letters = []
    latin = cyrillic = 0
    for c in text:
        if c.isalpha():
            name = unicodedata.name(c, "")
            if name.startswith("LATIN"):
                latin += 1
                latin_letters.append(c)
            elif name.startswith("CYRILLIC"):
                cyrillic += 1
    if cyrillic and all(ord(c) in LATIN_HOMOGLYPHS for c in latin_letters):
        return False
    return latin > cyrillic


def stem(normalized: str) -> str:
    """Drop an adjectival surname ending or a single final vowel."""
    stemmed = ADJ_ENDING.sub(r"\1", normalized)
    if stemmed == normalized and len(normalized) >= 6:
        stemmed = re.sub(r"[аеиоуя]$", "", normalized)
    return stemmed


def stem_latin(normalized: str) -> str:
    """Drop a Polish adjectival surname ending (-ski/-ska/-skiego…)."""
    return LATIN_ADJ_ENDING.sub(r"\1", normalized)


def default_edits(pattern: str) -> int:
    """Edit allowance: a four-letter stem matches exactly, longer stems allow about 1 per 4 letters."""
    return 0 if len(pattern) <= 4 else len(pattern) // 4


def substring_distance(pattern: str, text: str) -> int:
    """Smallest edit distance from pattern to any substring of text."""
    if not pattern:
        return 0
    previous = [0] * (len(text) + 1)
    for i, pc in enumerate(pattern, 1):
        current = [i] + [0] * len(text)
        for j, tc in enumerate(text, 1):
            current[j] = min(previous[j - 1] + (pc != tc), previous[j] + 1, current[j - 1] + 1)
        previous = current
    return min(previous)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class NoDoctypeTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, public_id, system_id):
        raise ET.ParseError("DOCTYPE/ENTITY in XML is not supported")


def read_lines(path: Path, json_fields: list[str]) -> list[list[str]]:
    """Return the lines of a page; a line may have several alternative readings."""
    suffix = path.suffix.lower()
    if suffix == ".txt":
        page, _, remainder = path.read_text(encoding="utf-8-sig").partition("\f")
        if "\f" in remainder or remainder.strip():
            raise ValueError("a TXT file must describe exactly one page")
        return [[line] for line in page.splitlines() if line.strip()]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            if "lines" not in data:
                raise ValueError("a JSON page must contain a lines array")
            data = data["lines"]
        if not isinstance(data, list):
            raise ValueError("JSON lines must be an array")
        lines = []
        # Escaped unpaired surrogates in JSON cannot be emitted as UTF-8 text.
        for item in data:
            if isinstance(item, str):
                item.encode("utf-8")
                variants = [item] if item.strip() else []
            elif isinstance(item, dict):
                if not any(key in item for key in json_fields):
                    raise ValueError("the JSON line has none of the given text fields")
                variants = []
                for key in dict.fromkeys(json_fields):
                    value = item.get(key)
                    if value is None:
                        continue
                    if not isinstance(value, str):
                        raise ValueError(f"JSON line field {key!r} must be text")
                    value.encode("utf-8")
                    if value.strip():
                        variants.append(value)
            else:
                raise ValueError("a JSON line must be text or an object")
            if variants:
                lines.append(variants)
        return lines
    if suffix != ".xml":
        raise ValueError("only .xml, .json and .txt are supported")
    parser = ET.XMLParser(target=NoDoctypeTreeBuilder())
    root = ET.fromstring(path.read_bytes(), parser=parser)
    if _local(root.tag) not in {"PcGts", "alto"}:
        raise ValueError("expected PAGE XML or ALTO")
    pages = [element for element in root.iter() if _local(element.tag) == "Page"]
    if len(pages) != 1:
        raise ValueError("an XML file must describe exactly one page")
    lines = []
    for element in root.iter():
        name = _local(element.tag)
        if name == "TextLine":
            variants = []
            for child in element:
                if _local(child.tag) == "TextEquiv":
                    for unicode in child:
                        if _local(unicode.tag) == "Unicode" and unicode.text and unicode.text.strip():
                            variants.append(unicode.text)
            if not variants:  # ALTO: TextLine/String@CONTENT
                words = [s.get("CONTENT", "") for s in element if _local(s.tag) in {"String", "HYP"}]
                text = " ".join(w for w in words if w)
                if text.strip():
                    variants.append(text)
            if variants:
                lines.append(list(dict.fromkeys(variants)))
    return lines


def searchable(lines: list[list[str]], latin: bool = False) -> list[tuple[str, str]]:
    """Pairs (normalised text, source line), including lines joined across a word break.

    latin=True: the Latin channel (for Latin-script terms); otherwise Cyrillic.
    """
    norm = normalize_latin if latin else normalize
    out = []
    for variants in lines:
        for raw in variants:
            if raw:
                out.append((norm(raw), raw))
    for first_line, second_line in zip(lines, lines[1:]):
        for first in first_line:
            if first.rstrip().endswith(HYPHENS):
                for second in second_line:
                    if second:
                        out.append((norm(first) + norm(second), f"{first.strip()} | {second.strip()}"))
    return out


@dataclass
class Term:
    label: str
    patterns: list[str]
    latin_patterns: list[str] = field(default_factory=list)


@dataclass
class PageResult:
    page: str
    source_file: str = ""
    terms: dict[str, tuple[int, str]] = field(default_factory=dict)

    @property
    def score(self) -> tuple[int, int]:
        return (len(self.terms), -sum(d for d, _ in self.terms.values()))


def parse_terms(values: list[str]) -> list[Term]:
    terms = []
    labels = set()
    pattern_groups = set()
    for value in values:
        variants = [v.strip() for v in value.split("|") if v.strip()]
        cyrillic_variants = [v for v in variants if not is_latin_term(v)]
        latin_variants = [v for v in variants if is_latin_term(v)]
        patterns = sorted({stem(normalize(v)) for v in cyrillic_variants if len(normalize(v)) >= 3})
        latin_patterns = sorted({stem_latin(normalize_latin(v)) for v in latin_variants
                                 if len(normalize_latin(v)) >= 3})
        if not patterns and not latin_patterns:
            raise argparse.ArgumentTypeError(f"term too short: {value!r}")
        group = (tuple(patterns), tuple(latin_patterns))
        if variants[0] in labels or group in pattern_groups:
            raise argparse.ArgumentTypeError(f"duplicate search term: {value!r}")
        labels.add(variants[0])
        pattern_groups.add(group)
        terms.append(Term(variants[0], patterns, latin_patterns))
    return terms


def search_page(page: str, lines: list[list[str]], terms: list[Term], max_edits: int | None) -> PageResult:
    result = PageResult(page)
    channels = {False: searchable(lines)}
    if any(term.latin_patterns for term in terms):
        channels[True] = searchable(lines, latin=True)
    for term in terms:
        best = None
        candidates = [(p, False) for p in term.patterns] + [(p, True) for p in term.latin_patterns]
        for pattern, latin in candidates:
            texts = channels[latin]
            limit = default_edits(pattern) if max_edits is None else max_edits
            for normalized, raw in texts:
                if len(pattern) > len(normalized) + limit:
                    continue
                if pattern in normalized:
                    distance = 0
                elif limit == 0:
                    continue
                else:
                    distance = substring_distance(pattern, normalized)
                if distance <= limit and (best is None or distance < best[0]):
                    best = (distance, raw)
                if best is not None and best[0] == 0:
                    break
            if best is not None and best[0] == 0:
                break
        if best is not None:
            result.terms[term.label] = best
    return result


def collect(paths: list[Path]) -> tuple[list[Path], list[str]]:
    files = []
    errors = []
    empty_dirs = []
    seen = set()
    for path in paths:
        try:
            if path.is_dir():
                candidates = [p for p in sorted(path.iterdir()) if p.is_file() and p.suffix.lower() in SUFFIXES]
                if not candidates:
                    empty_dirs.append(path)
            elif path.is_file() and path.suffix.lower() in SUFFIXES:
                candidates = [path]
            else:
                errors.append(f"{path}: file missing or format not supported")
                continue
            for candidate in candidates:
                identity = candidate.resolve()
                if identity not in seen:
                    files.append(candidate)
                    seen.add(identity)
        except OSError as exc:
            errors.append(f"{path}: {exc}")
    if files or errors:
        errors.extend(f"{path}: no recognition files in the folder (.xml, .json, .txt)" for path in empty_dirs)
    return files, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="+", type=Path, help="files or folders with recognised page text")
    parser.add_argument("--term", action="append", required=True,
                        help="search term; variants separated by \"|\". Repeat for several people or words of the entry")
    parser.add_argument("--min-terms", type=int, default=1, help="how many different terms must match on a page")
    parser.add_argument("--max-edits", type=int, help="edit allowance; default 0 for a stem of up to 4 letters, otherwise length // 4")
    parser.add_argument("--json-field", action="append", dest="json_fields",
                        help="line field in JSON (repeatable); default text")
    parser.add_argument("--top", type=int, default=50, help="how many pages to show")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        terms = parse_terms(args.term)
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))
    if args.min_terms < 1 or args.min_terms > len(terms):
        parser.error("--min-terms must be between 1 and the number of different terms")
    if args.max_edits is not None and args.max_edits < 0:
        parser.error("--max-edits must be non-negative")
    if args.top < 0:
        parser.error("--top must be non-negative")
    files, input_errors = collect(args.paths)
    if not files and not input_errors:
        parser.error("no recognition files found (.xml, .json, .txt)")
    results, empty, failed = [], [], []
    for path in files:
        try:
            lines = read_lines(path, args.json_fields or ["text"])
        except (ET.ParseError, ValueError, OSError) as exc:
            failed.append(f"{path}: {exc}")
            continue
        if not lines:
            empty.append(str(path))
            continue
        result = search_page(path.stem, lines, terms, args.max_edits)
        result.source_file = str(path)
        results.append(result)
    hits = [r for r in results if len(r.terms) >= args.min_terms]
    hits.sort(key=lambda r: r.score, reverse=True)
    summary = {
        "pages_total": len(files), "pages_with_text": len(results),
        "files_with_text": [r.source_file for r in results], "input_errors": input_errors,
        "pages_without_text": empty, "pages_failed": failed, "pages_matched": len(hits),
        "matches_shown": min(args.top, len(hits)), "min_terms": args.min_terms,
        "terms": [{"label": t.label, "patterns": t.patterns, "latin_patterns": t.latin_patterns,
                   "edit_limits": {p: default_edits(p) if args.max_edits is None else args.max_edits
                                   for p in t.patterns + t.latin_patterns}} for t in terms],
    }
    if args.json:
        summary["matches"] = [
            {"page": r.page, "source_file": r.source_file,
             "terms": {k: {"edits": d, "line": raw} for k, (d, raw) in r.terms.items()}}
            for r in hits[: args.top]
        ]
        json.dump(summary, sys.stdout, ensure_ascii=False, indent=2)
        print()
        return 1 if failed or input_errors else 0
    print(f"Pages: {len(files)}, with text: {len(results)}, with matches (≥{args.min_terms}): {len(hits)}")
    if empty:
        print(f"No recognised text ({len(empty)}): {', '.join(empty[:20])}{' …' if len(empty) > 20 else ''}")
    for line in input_errors + failed:
        print(f"File not read: {line}")
    for r in hits[: args.top]:
        found = "; ".join(f"{k} [{d}] «{raw}»" for k, (d, raw) in r.terms.items())
        print(f"{r.source_file}\t{len(r.terms)}/{len(terms)}\t{found}")
    print("Check the pages found against the image. No match does not prove the entry is absent.")
    return 1 if failed or input_errors else 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from research_common import configure_utf8_stdio

    configure_utf8_stdio()
    sys.exit(main())
