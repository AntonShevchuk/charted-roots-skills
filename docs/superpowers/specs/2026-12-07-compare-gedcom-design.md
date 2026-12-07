# compare-gedcom: what the main tree is missing, compared with other GEDCOMs

## Intent

The user keeps their main family tree on Ancestry and has other trees for the
same families elsewhere (MyHeritage today). Each other tree holds facts the
main tree lacks. The user wants a to-do list of edits to make **by hand on
Ancestry** so the main tree catches up. Nothing is written to any `.ged`.

The list has three parts:

1. **Missing people:** people found in another file with no counterpart in
   the main file. Say who they are and how they connect to people who are in
   the main tree.
2. **Gaps:** for people in both files, an event-by-event list of what to
   change in the main tree.
3. **Links to add:** family links (parent, child, spouse) the other file has
   and the main tree lacks (user decision).

## Goals

- Match people across files that share **no IDs** (Ancestry INDI xrefs vs
  MyHeritage xrefs are unrelated), robustly enough for ~1,000 people.
- Report, per matched person, every event where the main file:
  - **lacks the event entirely** and the other file has it (for example, a
    burial only MyHeritage records);
  - has the event but **no date**, while the other file has one;
  - has the event but **no place**, while the other file has one;
  - has a **less specific place** that the other file's place refines
    (main "Germany", other "Bremen, Bremen, Germany"; user decision);
  - has the event but **no description**, while the other file has one
    (the event's value/`TYPE` text, e.g. occupation "Bauer", or a `NOTE`);
  - has an **approximate date** (`ABT`/`EST`/`CAL`, `BEF`/`AFT`, `BET…AND`,
    `FROM…TO`, or month/year only) while the other file has a more precise
    date that is consistent with it.
- List uncertain matches separately for the user to confirm, never silently
  merged into the gap list.
- Accept one main file and **one or more** other files.

## Non-goals

- Writing or merging GEDCOM, or touching a vault. (Vault sync is
  `sync-gedcom`'s job.)
- Reporting the reverse direction (what the other file is missing).
- Reporting values that **disagree** (different exact dates, places that
  differ rather than refine). The user asked for gaps and approximations only. A conflict line
  could come later.
- Comparing sources, citations, media.
- Remembering the user's confirm/reject answers between runs (user
  decision: no decisions file; the user decides by eye each run).

## Anti-goals

- A false match that turns into confident "fix" lines on the wrong person.
  Precision over recall: when unsure, put the pair in "please confirm" or
  leave the person in "missing", with the best candidate named.
- Leaking data: the tree holds living people. No web, upload or e-mail.

## Constraints

- Python 3.10+, standard library only, lives in `plugins/charted-roots/lib/`
  like the other CLIs. Tests in `lib/tests/`, synthetic fictional fixtures
  only.
- Reuse `crsync.gedcom.parse` (already handles MyHeritage `EVEN`/`TYPE`
  labels such as `MARR`, `Taufe`, `Verlobung`) and `crsync.dates`
  (`meaning`, `bounds`, `from_gedcom`).
  Note: `parse` drops non-travel `EVEN` blocks into `tree.suppressed`
  (e.g. `Reference Number`); those are not compared.
- Skill name is imperative verb–object: `compare-gedcom`.
- Update `lib/README.md` with the new CLI (flags, exit codes).
- No vault required; runs from any directory with paths given.

## Approaches considered

1. **Name + dates, then propagate through family links (chosen).** Seed
   matches from strong name+date agreement, then match parents, spouses and
   children of already-matched people, which resolves same-name relatives and
   women under married vs maiden surnames. Each pair gets a confidence level.
   More code, but the only option that holds up at this size.
2. **Name + birth year only.** Simple, but produces false matches between
   same-name relatives (several Johann Beckers) and misses spelling or
   name-order variants. Rejected: it would corrupt both lists.
3. **Claude reads both files.** Rejected: 2.4 MB and 1.4 MB of GEDCOM
   doesn't fit a reliable manual comparison.

## Design

### CLI

```
python3 <lib>/gedcom_compare.py --main FamilyTree.ged --other MyHeritage.ged [--other X.ged ...]
        [--json] [--out FILE] [--min-confidence high|medium]
```

- Default human-readable Markdown on stdout; `--json` for the skill;
  `--out` also writes the report to a file.
- Exit codes like `gedcom_check.py`: 0 nothing to report, 1 findings,
  2 could not run (bad flags, missing/unreadable file).
- Each other file is compared with the main file independently; the report
  has one section per other file.

### Module `crsync/compare.py`

**Name normalisation** (for comparison only):
- casefold, strip diacritics (NFKD), drop `/`, punctuation; particles `von`,
  `van`, `de` treated as optional; `ß`→`ss`.
- Cyrillic names are compared in Cyrillic. Additionally a simple
  transliteration (Ukrainian/Russian → Latin) so `Шевчук` can match
  `Shevchuk`; both scripts appear in both files.
- Given names: token set; a match when the first given name agrees or one
  token set contains the other (`Anna` vs `Anna Margarethe`). Patronymics
  (`Юрійович`, `Емелианов`) are a token like any other.
- Surnames: primary surname plus every alternate name (`alt_names`, AKA) are
  candidates, so a married name in one file can meet a maiden name in the
  other.
- Similarity: `difflib.SequenceMatcher` ratio on normalised strings
  (catches `Krottnauer`/`Krottnaurer`).

**Scoring a candidate pair** (main person M, other person O):
- sex must not contradict (both known and different → reject);
- name score from surname and given-name similarity;
- date score from birth and death: compatible if `dates.bounds` ranges
  overlap; exact agreement scores higher; incompatible years (bounds don't
  overlap) → strong penalty / reject;
- family score: count of already-matched relatives (parents, spouses,
  children) that correspond.

**Matching passes:**
1. *Seed:* pairs with strong name score **and** compatible birth or death
   with at least year precision, and which are mutually best (M's best is O
   and O's best is M). These are `high`.
2. *Propagate:* repeatedly, for each matched pair, compare their unmatched
   parents/spouses/children by role (father↔father, spouse↔spouse,
   children among children). Accept with a looser name threshold, since the
   family position is evidence. `high` if names and dates agree, `medium` if
   only names agree and dates are absent on one side.
3. *Leftovers:* the remaining unmatched O with a best M candidate above a
   minimal threshold become `low` ("please confirm"). Otherwise O is
   **missing**.

Each pair is one-to-one. Ties (two equally good candidates) are never
auto-accepted; they go to "please confirm" listing both.

Only `high` and `medium` pairs (configurable by `--min-confidence`) produce
gap lines. `low` pairs appear only in "please confirm", and each confirm item
**lists the gap lines it would produce** under it, so the user can judge
the match and act on it in one place. Nothing is remembered between runs.

### Event alignment for a matched pair

Events are compared per type (the parser's `event_type`, so `BAPM` and
MyHeritage `EVEN/Taufe` agree). Family events (`MARR`, `DIV`, `ENGA`) are
compared through the matched spouse: M's marriage to M-spouse vs O's
marriage to the counterpart of M-spouse.

Within one type, events are paired by date compatibility (overlapping
bounds), then by place similarity, then by order. Single-occurrence types
(birth, death, burial, christening) pair directly. Multi-occurrence types
(residence, census, occupation, immigration) pair only when date or place
corresponds; an unpaired O event of such a type is reported as missing.

For each pair, gap lines as listed in Goals. "More precise" for the
approximate-date rule: O's date is a single day/month/year without
qualifier, its precision is finer than M's (or M has a qualifier and O
doesn't), and O's date falls within `dates.bounds` of M's. If it falls
outside, it's a conflict, a non-goal; it's skipped.

"Less specific place": split both PLAC values on commas, normalise each
component (as names: casefold, diacritics, transliteration), drop empty
components. M's place is less specific when its components are a proper
suffix-aligned subsequence of O's (M `Germany` vs O `Bremen, Bremen,
Germany`; M `Sumy, Ukraine` vs O `Okhtyrka, Sumy, Ukraine`). Any other
difference is a conflict and skipped.

### Links to add

After matching, for every family link in O (parent→child via FAMC/FAMS,
spouse via FAM) where both ends are matched to main people:
if the corresponding link is absent in the main tree, report it
(`kind: missing_link`, e.g. "add Karl Becker as father of Anna Becker").
Where one end is a missing person, the link is described in that missing
person's entry instead, and a family event (e.g. marriage) with that person
is listed there too, not as a gap.

Events whose main value is empty on both sides are ignored. An O event
with no date, place and description carries no information and is not
reported as missing.

### Report

```
# Main: FamilyTree.ged (Ancestry, exported 7 Dec 2026)
## Compared with: MyHeritage.ged (MyHeritage, exported 07 DEC 2026)
Summary: 612 matched (540 high, 72 medium), 18 to confirm, 63 missing; 410 gaps for 230 people

### Gaps to fill in the main tree
#### Карл Вільгельм Becker (b. 1851)  main @I123@ ↔ other @I45@  [high]
- Birth 3 MAR 1851: add place "Bremen, Germany"
- Death ABT 1910: date is approximate; other has 14 JUN 1909
- Burial: missing; other has 17 JUN 1909, Bremen
...

### Links to add
- Karl Becker @I…@ is father of Anna Becker @I…@ in other; not linked in main

### Please confirm these matches
- main Johann Becker (b. ABT 1820) @I…@ ?= other Johann Adam Becker (b. 1821) @I…@ — name 0.82, birth compatible, no shared relatives
  - if same: Birth ABT 1820: date is approximate; other has 4 MAY 1821

### People missing from the main tree
- Clara Orthobia Irena Eichholz (b. 1878, d. 1950) @I…@ — daughter of Karl Eichholz (main @I…@), wife of …
```

Each person line has name, life years, both xrefs; each missing person
names their relations to people who *are* matched (so the user knows where
to attach them on Ancestry); missing people with no matched relative are
grouped at the end. Missing people are listed with their own event
summaries (birth/death date and place) so they can be added.

JSON mirrors this: `{main, others: [{file, host, exported, summary,
matches: [...], confirm: [...], missing: [...]}]}`; each gap
`{event, kind, main: {date, place, description}, other: {...}, fix}` where
`kind` ∈ `missing_event`, `missing_date`, `missing_place`,
`less_precise_place`, `missing_description`, `approximate_date`,
`missing_link`. Each `confirm` item carries the same `gaps` list.

### Skill `skills/compare-gedcom/SKILL.md`

Triggered when the user asks to compare GEDCOM files, find what the main
tree lacks, or merge facts from another tree. Steps: confirm main and other
files (default main `FamilyTree.ged` if present), run with `--json`,
present summary → gaps (per person table) → links to add → confirm list
(with would-be gaps) → missing people,
offer to save the full report to a file the user names, never edit `.ged`,
nothing external. Mentions `validate-gedcom` as a useful step on each file
first.

### Tests

Synthetic GEDCOM fixtures (fictional names) covering: spelling variant
match, maiden/married surname match via propagation, two same-name
relatives disambiguated by parents, Cyrillic↔Latin match, tie → confirm,
each gap kind, approximate-but-conflicting date not reported, place
refinement vs differing place, missing link between two matched people, missing
person with relation to a matched person, CLI exit codes.

## Calls made by the designer (check these)

- Tuning runs on the user's real files locally, on their machine; no data
  leaves it, tests use only fictional fixtures. Optional ground truth: pairs
  the user knows are / aren't the same person.
- Family events compared through the matched spouse.
- Undated multi-occurrence events (occupation, residence) pair by
  description/place; MyHeritage `_MARNM` and event `NOTE` may be read in
  `compare.py` if the parser doesn't expose them (parser stays unchanged
  for other consumers unless a field is additive).
- Default `--min-confidence medium`.

## Left to the builder

- Exact score weights and thresholds; tune on the real files and record the
  numbers in the code with a reason, not in docs.
- Transliteration table details.
- Markdown wording and per-section ordering (sort by surname, then given
  name).
- Whether `--limit` is needed for terminal output (follow `gedcom_check`).
