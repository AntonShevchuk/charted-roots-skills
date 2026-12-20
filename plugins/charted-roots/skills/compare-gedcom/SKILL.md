---
name: compare-gedcom
description: Use when asked to compare GEDCOM files, or to find what the main tree (usually Ancestry) is missing compared with another tree (MyHeritage, …) — people to add, events missing a date, place or description, approximate dates, less specific places, family links. Lists the edits to make by hand in the main tree's host; never edits a .ged.
---

# Compare GEDCOM files

The user keeps one main tree (usually on Ancestry) and other trees of the same families elsewhere. This skill lists what the main tree should take over from the others, as edits the user makes by hand in the main tree's host. No vault is needed.

- **Matching, gap kinds, flags, JSON, exit codes:** `<lib>/README.md` (§ gedcom_compare). `<lib>` is `${CLAUDE_SKILL_DIR}/../../lib`.

```sh
python3 <lib>/gedcom_compare.py --main <main.ged> --other <other.ged> [--other <more.ged>] --json
```

Exit 0: nothing to add. Exit 1: findings. Exit 2: the run did not start (bad flags, no `--other`, missing or unreadable file); say why, it is not a pass.

## Steps

1. **Files.** Ask which file is the main tree and which are the others, unless the user said. Default main: `FamilyTree.ged` in the current directory. Suggest `validate-gedcom` on each file first if it has not been run: duplicates in either file make matching noisier.
2. **Run** the command above. The files share no IDs, so people are matched by name, dates and family; `--min-confidence high` keeps only the surest matches in the gap list (default `medium`).
3. **Present**, per other file, in this order:
   - **Summary** line: matched (high / medium), to confirm, missing, gaps, links.
   - **Gaps:** one table per person (heading: name, life years, both xrefs, confidence) in the report's layout — columns `Event | Date | Place | Description | Flag`, two rows per event: the main tree's values with the flag (`-` value missing in main, `≈` main less exact, `+` event missing in main), then the other file's values. With more than about 40 people, give counts per gap kind and per event first and offer the full list.
   - **Links to add:** parent and spouse links between two people both trees hold.
   - **Please confirm:** each uncertain match with its candidates and the gaps it would bring if it is the same person. The user decides by eye; nothing is remembered between runs.
   - **Missing people:** grouped by the person in the main tree they attach to (the relation text names them), with birth, death and marriage details to enter. People attached to nobody in the main tree come last.
4. **Offer** to save the Markdown report (`--out FILE`, without `--json`) to a file the user names. Write it only there.
5. **Next step:** the user makes the edits in the host, exports again and re-runs the comparison; `sync-gedcom` then brings the new export into the vault, if there is one.

## Never

- Edit a `.ged`. Changes are made in the host, then re-exported.
- Treat a "please confirm" pair as a match without the user's say.
- Send names or findings anywhere external (web search, upload, e-mail); the trees hold living people.
