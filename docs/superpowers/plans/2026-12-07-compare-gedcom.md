# compare-gedcom Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A read-only CLI and skill that match people between a main GEDCOM and other GEDCOMs and list what the main tree lacks: missing people, event gaps, links to add.

**Architecture:** Three focused modules in `crsync`: `namekey` (name normalisation, transliteration, similarity), `compare` (person matching: seed → propagate → leftovers), `gaps` (event alignment, gap kinds, place refinement, links, missing-person context). A CLI `gedcom_compare.py` renders Markdown or JSON. A skill wraps it.

**Tech Stack:** Python 3.10+ standard library (`difflib`, `unicodedata`, `dataclasses`), `unittest`. Reuses `crsync.gedcom.parse` and `crsync.dates`.

**Spec:** `docs/superpowers/specs/2026-12-07-compare-gedcom-design.md`

## Global Constraints

- Standard library only; no dependencies. Tests run from `plugins/charted-roots/lib`: `python3 -m unittest discover -s tests -t .`
- Never write to any `.ged`. No network.
- Test fixtures use fictional names only; never point tests at `../family`.
- Gap `kind` values exactly: `missing_event`, `missing_date`, `missing_place`, `less_precise_place`, `missing_description`, `approximate_date`, `missing_link`.
- Confidence values exactly: `high`, `medium`, `low`. Default `--min-confidence medium`.
- Exit codes: 0 nothing to report, 1 findings, 2 could not run.
- Skill name `compare-gedcom`. `crsync.gedcom` is not changed except additively.

## Review Focus

1. Two people with the same name and birth year in the other file (father and son both "Johann Becker"): neither gets auto-matched by name alone; family context decides or both go to confirm.
2. A person with no dates at all on one side: can match only through family propagation (`medium`), never as a seed.
3. Married-surname vs maiden-surname women: match through spouse propagation using `alt_names`.
4. Approximate main date and a precise other date *outside* its bounds: no line (conflict is a non-goal).
5. Other-file event carrying no date, place or description: never reported as `missing_event`.

Each has a test in the owning task (Tasks 2 and 3).

---

### Task 1: Name keys (`crsync/namekey.py`)

**Files:**
- Create: `plugins/charted-roots/lib/crsync/namekey.py`
- Test: `plugins/charted-roots/lib/tests/test_namekey.py`

**Interfaces:**
- Produces:
  - `norm(text: str) -> str`: casefold, NFKD with combining marks dropped, `ß`→`ss`, Cyrillic transliterated to Latin, punctuation → space, whitespace collapsed.
  - `tokens(text: str) -> list[str]`: `norm(text).split()` minus particles `{"von", "van", "de", "der", "zu"}`.
  - `name_score(given_a, surnames_a: list[str], given_b, surnames_b: list[str]) -> float` in 0..1: best surname similarity across both candidate lists (`difflib.SequenceMatcher` on joined surname tokens) times weight + given-name score (1.0 if one token set contains the other or first tokens equal, otherwise SequenceMatcher on first tokens). Weights are the builder's; record them as module constants with a reason.
  - `person_names(ind: gedcom.Individual) -> tuple[str, list[str]]`: given name (`ind.given` or name minus surname) and surname candidates (`ind.surname` plus last token(s) of each `alt_names` entry).

Transliteration: one table covering Ukrainian and Russian letters (`ш`→`sh`, `щ`→`shch`, `ч`→`ch`, `ж`→`zh`, `х`→`kh`, `ц`→`ts`, `ю`→`yu`, `я`→`ya`, `є`→`ye`, `ї`→`yi`, `і`→`i`, `и`→`y`, `й`→`y`, `ы`→`y`, `э`→`e`, `ё`→`e`, `ь`/`ъ`→``, `г`→`h`; Russian-origin `г` may be `g`, so `norm` also yields a variant with `g`, and `name_score` takes the max over variants).

- [ ] **Step 1: Write failing tests**

```python
class Norm(unittest.TestCase):
    def test_diacritics_and_eszett(self):
        self.assertEqual(namekey.norm("Müßig"), "mussig")
    def test_cyrillic(self):
        self.assertEqual(namekey.norm("Шевчук"), "shevchuk")
    def test_particles_dropped(self):
        self.assertEqual(namekey.tokens("von Testhausen"), ["testhausen"])

class Score(unittest.TestCase):
    def test_spelling_variant(self):
        self.assertGreater(namekey.name_score("Maria", ["Testnauer"], "Maria", ["Testnaurer"]), 0.85)
    def test_given_subset(self):
        self.assertGreater(namekey.name_score("Anna", ["Muster"], "Anna Margarethe", ["Muster"]), 0.9)
    def test_cyrillic_vs_latin(self):
        self.assertGreater(namekey.name_score("Петро", ["Вигаданко"], "Petro", ["Vyhadanko"]), 0.85)
    def test_different_people(self):
        self.assertLess(namekey.name_score("Anna", ["Muster"], "Karl", ["Beispiel"]), 0.5)
    def test_alt_surname(self):
        self.assertGreater(namekey.name_score("Anna", ["Muster", "Beispiel"], "Anna", ["Beispiel"]), 0.9)
```

- [ ] **Step 2: Run `python3 -m unittest tests.test_namekey`** — Expected: ImportError / FAIL.
- [ ] **Step 3: Implement the four functions.**
- [ ] **Step 4: Run tests** — Expected: OK.
- [ ] **Step 5: Commit** `compare-gedcom: name keys`.

---

### Task 2: Person matching (`crsync/compare.py`)

**Files:**
- Create: `plugins/charted-roots/lib/crsync/compare.py`
- Test: `plugins/charted-roots/lib/tests/test_compare.py`

**Interfaces:**
- Consumes: `namekey.name_score`, `namekey.person_names`, `gedcom.parse`, `dates.bounds`.
- Produces:
  - `@dataclass Match: main: str; other: str; confidence: str; score: float; reason: str` (xrefs without `@`).
  - `@dataclass Candidate: other: str; options: list[Match]` (low-confidence or tie).
  - `@dataclass Matching: matches: dict[str, Match]` keyed by other xref; `confirm: list[Candidate]`; `missing: list[str]` (other xrefs); `by_main: dict[str, str]` main→other.
  - `relatives(tree, xref) -> dict[str, list[str]]` with keys `father`, `mother`, `spouse`, `child` (birth relations via FAMC/FAMS).
  - `life(ind) -> tuple[str, str]`: raw birth and death date (first BIRT/CHR/BAPM; first DEAT/BURI).
  - `match(main: Tree, other: Tree) -> Matching`.

Algorithm (spec § Matching passes):
1. Blocking: index main people by first 3 chars of each normalised surname candidate and first given token; candidate set = union of blocks. Pair score = `name_score` + date term; a pair is rejected outright when sexes are both known and differ, or when birth (or death) bounds both exist and don't overlap.
2. Seed: name score ≥ seed threshold, at least one of birth/death compatible on both sides with year precision, mutual best, and the runner-up for either side is clearly lower (margin constant). → `high`.
3. Propagate until no change: for each match, pair unmatched relatives role by role (father↔father, mother↔mother, spouse↔spouse, child among children by best score) with the looser threshold. `high` if a date is compatible on both sides, else `medium`. Never accept if the relative's best candidate is ambiguous (tie).
4. Leftovers: unmatched other people whose best main candidate scores above the minimal threshold, or which tie → `Candidate` with up to 3 options, `low`. Others → `missing`.

- [ ] **Step 1: Write failing tests** with GEDCOM built by a local `ged_text(*records)` helper (HEAD + records + TRLR) and `helpers.ged()`:
  - `test_seed_exact_name_and_birth` → `high`.
  - `test_spelling_variant_matches` (Testnauer/Testnaurer, same birth) → matched.
  - `test_sex_conflict_rejected` → not matched.
  - `test_incompatible_birth_rejected` (1820 vs 1870) → missing.
  - `test_same_name_father_and_son_disambiguated_by_parents` (Review Focus 1): two "Johann Muster" in each file, b. 1820 and ABT 1850, son's mother matched → both matched to the right xref.
  - `test_same_name_no_context_goes_to_confirm`: two identical candidates in main, none in family → `confirm` with 2 options.
  - `test_undated_person_matches_through_parent` (Review Focus 2) → `medium`.
  - `test_married_surname_matches_through_spouse` (Review Focus 3): main wife "Anna /Beispiel/" (married) with alt NAME "Anna /Muster/", other wife "Anna /Muster/"; husbands seed-match → wife matched.
  - `test_unknown_person_missing`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_compare` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run tests** — Expected: OK.
- [ ] **Step 5: Commit** `compare-gedcom: person matching`.

---

### Task 3: Event gaps (`crsync/gaps.py`)

**Files:**
- Create: `plugins/charted-roots/lib/crsync/gaps.py`
- Test: `plugins/charted-roots/lib/tests/test_gaps.py`

**Interfaces:**
- Consumes: `compare.Matching`, `compare.relatives`, `dates.bounds`, `dates.meaning`, `namekey.norm`.
- Produces:
  - `@dataclass Gap: kind: str; event: str; main: dict; other: dict; fix: str; who: str` (`main`/`other` = `{"date", "place", "description", "line"}`; `who` = main xref, or other xref for confirm previews).
  - `place_refines(main_place: str, other_place: str) -> bool`: components split on commas, each `norm`ed, empties dropped; True when main's components are a proper suffix of other's components (`["germany"]` vs `["bremen","bremen","germany"]`).
  - `more_precise(main_raw: str, other_raw: str) -> bool`: True when main is approximate (qualifier ABT/EST/CAL/BEF/AFT, a range, or month/year precision) and other is a single unqualified date of finer precision whose bounds lie within main's `dates.bounds` (`None` bound = open).
  - `person_gaps(main: Tree, other: Tree, m_xref: str, o_xref: str, matching: Matching) -> list[Gap]`.

Alignment (spec § Event alignment): group events by `event_type`; individual events from `ind.events` skipping `folded`; family events from the person's FAMS families, comparing a main family to the other family whose spouse is matched to the main spouse (family gaps are attributed to the husband if matched, else the wife, so each appears once). Single types `birth, death, burial, christening, baptism, cremation` pair directly (first of each). Others pair by date compatibility, then `place_refines`/equal place, then equal `norm(description)`; leftovers on the other side with any of date/place/description → `missing_event`.

Per pair, in this order: `missing_date` (main empty, other has); else `approximate_date` (`more_precise`); `missing_place` (main empty) else `less_precise_place`; `missing_description` (main empty, other non-empty). `fix` text e.g. `add date 14 JUN 1909`, `date ABT 1910 is approximate; other has 14 JUN 1909`, `add place "Bremen, Germany"`, `place "Germany" is less specific; other has "Bremen, Bremen, Germany"`, `missing; other has 17 JUN 1909, Bremen`.

- [ ] **Step 1: Write failing tests** (one per gap kind plus):
  - `test_missing_event_burial`, `test_missing_date`, `test_missing_place`, `test_missing_description_occupation`, `test_approximate_date_reported` (ABT 1910 vs 14 JUN 1909), `test_month_only_is_approximate` (JUN 1909 vs 14 JUN 1909).
  - `test_approximate_outside_bounds_not_reported` (Review Focus 4: BEF 1900 vs 1905).
  - `test_less_precise_place` and `test_different_place_not_reported` ("Hamburg, Germany" vs "Bremen, Germany").
  - `test_empty_other_event_ignored` (Review Focus 5: other `1 BURI` with no children).
  - `test_marriage_gap_through_matched_spouse` (main FAM MARR without place, other FAM MARR with place → one `missing_place` on the husband).
  - `test_residences_pair_by_date` (two RESI on each side, one dated year differs) → only the unpaired other one is `missing_event`.
  - `place_refines` and `more_precise` unit tests with the spec's examples.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_gaps` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run tests** — Expected: OK.
- [ ] **Step 5: Commit** `compare-gedcom: event gaps`.

---

### Task 4: Links to add and missing-person context (`crsync/gaps.py`)

**Files:**
- Modify: `plugins/charted-roots/lib/crsync/gaps.py`
- Test: `plugins/charted-roots/lib/tests/test_gaps.py`

**Interfaces:**
- Produces:
  - `link_gaps(main, other, matching) -> list[Gap]`: for every other relation (father/mother/spouse of each matched person, via `compare.relatives`) where both ends are matched and the main tree lacks the corresponding relation → `Gap(kind="missing_link", event="father"|"mother"|"spouse", fix="add <name> (main @X@) as father of <name> (main @Y@)")`. Each spouse link reported once.
  - `@dataclass MissingPerson: xref: str; name: str; birth: dict; death: dict; relations: list[str]; events: list[dict]`; `relations` like `"daughter of Karl Muster (main @I3@)"`, `"wife of …"`, or relations to other missing people `"son of Hans Muster (missing @I9@)"`.
  - `missing_people(main, other, matching) -> list[MissingPerson]`, sorted: people with at least one matched relative first, then by surname, given name. `events` lists their family events with matched spouses (e.g. marriage date/place).

- [ ] **Step 1: Write failing tests:** `test_missing_father_link`, `test_existing_link_not_reported`, `test_spouse_link_once`, `test_missing_person_relation_to_matched`, `test_missing_person_marriage_listed`, `test_missing_people_sorted_attached_first`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: OK.
- [ ] **Step 5: Commit** `compare-gedcom: links and missing people`.

---

### Task 5: CLI, report and README (`gedcom_compare.py`)

**Files:**
- Create: `plugins/charted-roots/lib/gedcom_compare.py`
- Modify: `plugins/charted-roots/lib/README.md` (new § gedcom_compare after § gedcom_check)
- Test: `plugins/charted-roots/lib/tests/test_gedcom_compare_cli.py`

**Interfaces:**
- Consumes: everything above; `gedcheck.host_name(tree)` for the host label.
- Produces: `main(argv: list[str] | None = None) -> int`; flags `--main FILE` (default `FamilyTree.ged`), `--other FILE` (repeatable, required), `--json`, `--out FILE`, `--min-confidence {high,medium}` (default `medium`).
  - `compare_files(main_path, other_path, min_confidence) -> dict` (the JSON shape for one other file): `{file, host, exported, summary: {matched, high, medium, confirm, missing, gaps, people_with_gaps, links}, matches: [{main, other, main_name, other_name, life, confidence, gaps: [Gap…]}], links: [Gap…], confirm: [{other, other_name, life, options: [{main, main_name, life, score, reason, gaps: [Gap…]}]}], missing: [MissingPerson…]}`. Matches below `--min-confidence` move to `confirm`.
  - Top-level JSON: `{main: {file, host, exported}, others: [...]}`.
  - Markdown layout exactly as the spec's Report example: per other file: Summary line, `### Gaps to fill in the main tree` (only matches with gaps, `#### name (life)  main @X@ ↔ other @Y@  [confidence]` then `- Event date: fix`), `### Links to add`, `### Please confirm these matches` (with `  - if same: …` lines), `### People missing from the main tree`.
  - Exit 0 when every other file has no gaps, links, confirm or missing; 1 otherwise; 2 on bad flags (argparse), missing/unreadable file (message on stderr).

- [ ] **Step 1: Write failing tests** (style of `test_gedcom_check_cli.py`): `test_json_shape`, `test_markdown_sections_present`, `test_identical_files_exit_0`, `test_findings_exit_1`, `test_missing_file_exit_2`, `test_no_other_exit_2`, `test_out_writes_file`, `test_min_confidence_high_moves_medium_to_confirm`, `test_two_other_files_two_sections`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_gedcom_compare_cli` — Expected: FAIL.
- [ ] **Step 3: Implement CLI and README section** (purpose, usage block, flags, JSON shape, exit codes, "never writes the .ged").
- [ ] **Step 4: Run full suite** `python3 -m unittest discover -s tests -t .` — Expected: OK.
- [ ] **Step 5: Commit** `compare-gedcom: CLI and README`.

---

### Task 6: Skill, plugin metadata, tuning on the real files

**Files:**
- Create: `plugins/charted-roots/skills/compare-gedcom/SKILL.md`
- Modify: `plugins/charted-roots/.claude-plugin/plugin.json` (version `0.8.0`, add `compare-gedcom` to description), top-level `README.md` skill list if it enumerates skills, `CLAUDE.md` lib CLI list.
- Possibly modify: thresholds in `crsync/namekey.py` / `crsync/compare.py`.

- [ ] **Step 1: Write SKILL.md** in the style of `validate-gedcom/SKILL.md`: frontmatter `name: compare-gedcom`, description "Use when asked to compare GEDCOM files, find what the main tree (Ancestry) is missing compared with another tree (MyHeritage, …), or which people/events/dates/places to add. Lists missing people, event gaps and links to add; never edits the files." Steps: confirm main and other files; optionally `validate-gedcom` each first; run `python3 <lib>/gedcom_compare.py --main M --other O --json`; present summary → gaps per person (table: event, what to change) → links to add → confirm list with would-be gaps → missing people grouped by attachment point; with >40 people offer summary first; offer to save the Markdown report (`--out`) to a file the user names. Never: edit `.ged`, send anything external.
- [ ] **Step 2: Tune locally** (output stays on this machine; nothing committed from it): from `/Users/anton/Projects/family` run `python3 <lib>/gedcom_compare.py --main FamilyTree.ged --other MyHeritage.ged > /private/tmp/claude-501/s/080633344509/scratchpad/compare.md`. Check: matched count plausible (hundreds), spot-check 15 high matches and all ties for false matches, spot-check 10 missing people for missed matches. Adjust constants with a comment giving the reason (no names/figures from the real data in code or commits). Re-run tests.
- [ ] **Step 3: Run full suite** — Expected: OK.
- [ ] **Step 4: Commit** `compare-gedcom: skill; bump to 0.8.0`.
