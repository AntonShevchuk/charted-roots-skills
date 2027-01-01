# Archive documents

A document = a transcription note, plus (if downloaded) a scan beside it with the **same filename**. The filename is a slug only — `<Type>_<Year>_<Names>_<Place>_<Nr>` — never the archival code. The name the file arrived under goes in Document Details as `Original Filename`. A transcription without a scan is normal — the Source records where the image lives.

## Transcription template

```markdown
# <Type>: <Name(s)> (<Year>)

## Document Details
* **Document Type**: <native term (English gloss)>
* **Registry Number**: <NNN>
* **Place of Registration**: <Place>
* **Date of Registration**: <Date>
* **Source**: <Title>
* **URL**: <URL>
* **Archive**: <Archive Name>
* **Collection**: <Archive Collection>
* **Entry**: <Archive Entry>
* **Page**: <Page>
* **Original Filename**: <name the scan arrived under, with extension>

## Original Text (<Language>)
<verbatim>

## English Translation
<translation>
```

- **H1 `<Type>`** — short English genre from a small closed list (Birth Record, Birth Certificate, Baptism Record, Confirmation Record, Marriage Banns, Marriage Licence, Marriage Record, Marriage Certificate, Death Record, Death Certificate, Burial Record, Memorial, Census Entry, Family Register, Directory Entry, Index Entry, Press Notice, Obituary, Military Record, Draft Card, Passport, Passenger List, Naturalization Record, Probate, School Record, Correspondence, Family History, Finding Aid, …); extend deliberately. **Record** is an entry in a register — parish book, civil register (Haupt-, Neben- or Zweitregister, a certified register copy), ZAGS act, county return; **Certificate** is a document issued from it to a party (Urkunde, свидетельство, extract, certificate form). Register wins when the document is both. An index hit is `Index Entry`, not the event's record. Marriage names joined by `×`; undated `(n.d.)`.
- **`Document Type`** is always present and carries the register's own term. Every other bullet is optional — **omit, never placeholder**. Values come from the body, not the filename.
- **`## Original Text (<Language>)`** — language first, then an optional bare script word (`(German Kurrent)`) or comma qualifier (`(Russian, pre-reform orthography)`). Wrong: script alone, comma before a script, a language's default script. Keep the label set small; check it before inventing one.
- Every non-English original gets a **complete** `## English Translation` (boilerplate and marginalia included); both sections stay. English originals get none.
- Optional trailing sections, only these, in this order: `## Uncertain readings` (evidentiary — must survive reformatting), then `## Notes` (physical-artefact remarks only; no research, no cross-references).
- No frontmatter, no `---` rules, no links out. **A transcription is linked to, never from.**
- A note with Document Details but no `## Original Text` needs transcribing, not translating. A paraphrase under `## Original Text` is not a transcription — say so.
- Text flagged as handwritten and not fully legible is paraphrase; check the scan before relying on wording.

## What the Source carries

- **`## Linked records`**, with ` · ` between entries:
  - `- **Events:**`, `- **People:**` first (the document → record edges), then `- **Places:**`.
  - Cross-references: `- **Related document:**`, `- **Companion source:**`, `- **Derived from:**`, `- **Catalogue:**`, `- **Continued in:**`.
  - `- **Scan (<purpose>):**` — plain link, only for a scan the gallery does not convey.
  - `- **Note:**` — which copy, what was captured.
- `- **Events (<occasion>):**` is allowed when one document evidences two clusters; never alongside a generic `Events` bullet.
- `- **People:**` puts `(fact_type)` after each person matching the Citation `fact`; prose about a person goes outside the parentheses.
- Several transcriptions on one Source: group bullets under `**From [[<transcription>]]:**`.
- **Embed each transcription once**, at the foot, in a collapsed callout whose title copies the H1. Add a qualifier (`— copy`, `— p. 2`, `— scan <code>`) only to disambiguate identical titles. Re-sync titles when H1s change.

  ```markdown
  > [!quote]- <H1 text>
  > ![[<transcription filename>]]
  ```

- **One Source per entry (act).** Every reproduction of one entry shares its Source and one Citation per fact: other scans, crops, Haupt-/Neben-/Zweitregister, church-book duplicates, certificates issued from it, index hits. Qualify callouts (`— Nebenregister`, `— copy`); record differences between copies under `## Uncertain readings`.
- **A separate entry is a separate Source** — a church and a civil entry, an entry in a second parish, a notification entry. Ask where its information came from:
  - recorded independently → `- **Companion source:**`; may corroborate if the informants differ;
  - made from another entry (notice, Mitteilung, re-registration at residence) → derivative, `- **Derived from:**` to that Source; never counts as independent.
- No `repository` unless the document names one.
- **`- **People:** none` is a decision.** State the reason: subject unidentifiable · identification under open hypothesis · tested and refuted / family excluded · finding aid, not evidence. Never add a Citation without new evidence.

## Scan files

- Rasters are `.jpg` or `.pdf` only; convert PNG to JPEG quality 95 (`sips` on macOS, or ImageMagick).
- Multi-page → one consolidated PDF; delete the page files in the same commit.
- A JPG the user prepared themselves (e.g. a stitched register opening) stays a JPG; if it replaces a scan it takes that filename, and pages it lacks stay as separate labelled files.
- `_pN` means page of this document on split scans, page in the source on books/registers. Never renumber one into the other.
- **A same-named PDF does not make a JPG redundant** — compare embedded-image hashes before deleting. A cropped entry and the full archive download are complementary.
