# OpenHeritage: catalogue, page text and coverage by place

Read this file when the OpenHeritage MCP is connected, when the user asks to use or set it up, or when the question concerns Ukraine or Central Europe and needs any of these: which metric books survive for a settlement, where an archival designation is held, a name in transcribed pages, or a burial. Use it only once the user has authorised web work for this task (`privacy-and-safety.md`, section 0).

**Scope in this vault: read only.** Contributions (uploads, edits, research projects, catalogue review) need a personal token and fall outside this skill. OpenHeritage publishes its own agent skills (`/.well-known/agent-skills/`), some of them with write workflows. They are not part of this vault's workflow; where they differ, this skill and the vault's rules apply.

## 1. What it holds

[OpenHeritage](https://openheritage.online/) is a free, open catalogue focused on Ukraine and Central Europe. It holds:

- **Sources**: archival units with repository references and call numbers. A source holds documents, and a document holds pages with images and transcriptions.
- **Coverage by place**: which metric books, confession lists, revision lists and censuses are catalogued for a settlement, by decade.
- **Canonical places**: historical names, administrative path on a given date, and coordinates.
- **Memorials and cemeteries** with grave photos, historical photos, public research projects by surname, and surname maps.

The interface comes in 16 languages, and the records are the same in all of them. Totals are not verified here.

## 2. Access routes

- **MCP**: `https://openheritage.online/mcp`. It is anonymous and read-only, over Streamable HTTP. Connecting it is the user's decision. Suggest `claude mcp add --transport http --scope user openheritage https://openheritage.online/mcp` and run it only when asked. Discover the real tools and read their schemas. As of server version 3.3.10 (server card checked 20.12.2026; the tool list is unchanged since 3.2.10 on 01.12.2026) the tools are:
  - search: `search_records`, `search_sources`, `search_documents`, `search_page_text`, `search_repositories`, `search_collections`, `search_memorials`, `search_cemeteries`, `search_authors`;
  - places: `search_places`, `autocomplete_places`, `find_places_nearby`, `get_place`.

  There is no coverage tool. Details of sources, documents and pages come through `resources/templates/list` and `resources/read`.
- **REST without a token**. The OpenAPI document is at `https://openheritage.online/api/openapi/v1.json`; it redirects to the current versioned copy, so follow redirects. Interactive docs: `/api-docs`. Calls used below:
  - `GET /api/search?q=` (`entityTypes` is repeatable, `pageSize` is at most 100);
  - `/api/canonical-places?query=`;
  - `/api/source-coverage/matrix?placeId=`;
  - `/api/repositories?query=`;
  - `/api/sources/repository-links`;
  - `/api/sources/{id}`;
  - `/api/canonical-places/{id}/records-summary` (or `records-summary?ids=…`, up to six places): sources and photos counted for the place and every place that has belonged to it, plus cemeteries and researches inside its boundary or within 5 km of its point. A null count means unknown, never zero;
  - `/api/canonical-places/at-point?latitude=&longitude=&temporalContextDates=`: places whose outline holds a point, innermost first, and the nearest place within 5 km;
  - `/api/canonical-places/map/eras?west=&south=&east=&north=&zoom=&locale=`: the states an area belonged to over time, derived only from recorded relations. An empty list means none is recorded, not that the area had no state; check jurisdiction per `ex-ussr-locale-guide.md`.

  `entityTypes` values are singular and lowercase (`source`, `document`, `page`, `memorial-person`, `canonical-place`, …); any other spelling is a 400. **An unknown parameter name is ignored, not refused**, so a misspelt filter silently returns unfiltered results: check names against the OpenAPI document. `locale` sets the language of hit titles; `textLanguages` keeps only records whose own title or description is written (never machine-translated) in the given languages.

  Any public page can be returned as Markdown with `Accept: text/markdown`.
- **Browser**: `https://openheritage.online/uk/search?q=…` and the metric-book catalogue `https://openheritage.online/uk/sources/coverage?q=<settlement>`.

## 3. Tasks

### Which records survive for a settlement

1. **Choose the place.** Use `search_places` or `autocomplete_places` with `date` set to the event date (`yyyy-MM-dd`). Check the returned administrative path against the vault's Place note and the jurisdiction on that date (`ex-ussr-locale-guide.md`).
   - Place records carry `verificationStatus`, and many are `Unverified`.
   - A `locationStatus` such as `CanonicalFallback` or `Missing` means the path was not resolved from dated data.
   - For same-named places, choose by uezd and volost on the date, never by name alone. If two still fit, ask.
   - In REST `/api/canonical-places?query=`, `matchedName` shows which stored historical, church or source-mention name matched when it is not the display name. `temporalContextDates` only adds the administrative path valid at those dates and never filters; `date` does filter.
   - For a quick overview of what the site holds for the place, use `records-summary` (§ 2) before the coverage matrix.
2. **Check for duplicate place records.** One settlement may have several place records from different datasets. Coverage is counted per `placeId`. In a check of 01.12.2026, two records for one town returned different counts. Pass every plausible record: `matrix` takes 1–20 repeated `placeId`. `includePossible=true` adds sources whose locations only name the place.
3. **Get the units.** `/api/source-coverage/results?placeId=…&year=…` lists the units for chosen years, with `digitised`, `pageCount` and `hasEntries`. Narrow by record kind with `facet=record-kind:<code>` (prefix `!` to exclude; `/api/source-coverage/summary` gives the vocabulary). Matrix numbers count distinct sources, so a source spanning decades counts in each decade but once in a row total.
4. **Read the result correctly.** An empty cell means nothing is catalogued yet. It does not mean the records were lost. A `503` means the index is rebuilding: wait for `Retry-After`. Record the result in the Survey note as "OpenHeritage catalogue as of <date>", then continue with the archive's own inventories (`source-strategy.md`, checklist "Metric books and confession lists").

### Locating an archival designation (ф./оп./спр.)

A designation belongs to one repository. Never identify an archive, a source or a person from a bare `1-2-3`.

1. Find the repository with `search_repositories` or `/api/repositories?query=` and keep its UUID.
2. Run the exact lookup `/api/sources/repository-links?repositoryId=…&referenceCode=…` with the designation in the form given. Then try a few deliberate variants, one request at a time.
   - Keep suffixes (`спр. 3а`, `т.`, `арк.`) and leading zeroes.
   - If several repositories match the name, ask the user which one; do not search them all.
3. Verify every candidate with `/api/sources/{id}`: archive, designation, title, years, place and record type. Until they all agree, it is a possible match.
4. If no exact code is stored, search inside that repository by meaning: `/api/repositories/{id}/sources?query=` with a locality, parish, record type or year. Never search a bare number string (`1 2 3`): it is noise and proves nothing. `/api/repositories/{id}/summary` and `/collections` show the repository's fonds and opys with years.

Duck Inspector (`seed-sources.md`) answers the same question from other data. Neither is an independent confirmation of the other's mapping.

### A name in transcribed pages

- **Search.** Use `search_page_text` with `query`, optionally narrowed by `sourceId` or `documentId`. The REST equivalent is `entityTypes=page&allPages=true`.
  - The default `semantic=true` adds meaning-based matches, and such a hit may not contain the name at all. Use `semantic=false` for exact forms and check the passage.
  - Run the variant matrix one query at a time (SKILL.md, Workflow step 2): Cyrillic and Latin forms, and pre-reform orthography.
- **Know where the text came from.** `transcription.source` is `manual` (typed or corrected by a person), `page-xml`, `ocr`, `pdf-text` or `htr` (handwriting recognition made elsewhere and imported unchecked; `transcription.producedBy` names the tool and model). Treat `ocr`, `pdf-text` and `htr` as machine reading. Machine text is only for navigation (`source-strategy.md`, section 5, "Metric books with machine handwriting recognition").
- **Navigate before reading.** `GET /api/sources/{id}/documents` gives each document's `pageCount`, `hasEntries` and `entryCount`. When `hasEntries` is true, filter `/entries` (`filter=surname:"Петренко"`; quotes mean an exact value, otherwise a regex): structured and cheaper than pages. `.../pages` lists page metadata without text; for thousands of pages use `.../page-outline?facts=true`, whose `pageLabel` is the folio as written on the page and archives cite it. Page facts are filled by a model and may be corrected by a person: check them against the image before relying on them.
- **Read tables in the text.** Lines like `| 1 | Іван Петренко | 2 | |` are register rows, one cell per column with empty cells kept; a `|---|` line marks the row above as headings; a cell holding only `^^` continues the cell above; a row of only `**…**` words is a heading (a street, a village), not an entry. Read a value by its column.
- **Translations are not the record.** A page may carry translations (`kind`: `human` or `machine`; `stale: true` means the transcription changed since). Quote and cite the transcription; a machine translation was checked by nobody.
- **Check the image.** Fetch `/preview` (pass the page's `imageRotation` as `r` when it is not 0), then `/display`, and `/image` only when needed; `currentImage.fileSizeBytes` gives the cost first. MCP inlines at most 10 MiB of a resource; beyond that, follow the REST URL from the error. A `pdf-text` page has no image: open the PDF at `#page=<assetPageNo>`.
- **Empty results.** An empty result covers only the transcribed pages of what is catalogued. Record the query, filters and date in the Survey note. It is not a negative result about the person (`evidence-protocol.md`, "Negative results").

### Burials, research projects, surnames

- **Memorials and cemeteries** are contributed by users. Assess the inscription, the photo and the transcription separately (`source-strategy.md`, section 6, "Burial search and checking candidates").
- **Public research projects and surname maps** are leads. Never treat another researcher's project as independent of the vault's upstream tree.
- **Profiles.** Link to profiles only. Do not collect profile or contact data.

## 4. Recording

- **Survey note.** Record the tool or endpoint, the exact query, filters, date, number of hits and the IDs returned.
- **Keeping a record.** A record worth keeping goes through `add-archive-record`.
  - The Source is the archival unit (archive, ф./оп./спр., арк.), not OpenHeritage.
  - OpenHeritage is where it was read. Put the page link `https://openheritage.online/uk/documents/<documentId>/pages/<pageKey>` in `URL` (add `?q=<query>` when showing it to the user to highlight the searched words) and note which copy it is.
  - The same scan on OpenHeritage and on FamilySearch is one archival item (SKILL.md, Evidence rule 1).
- **Titles.** Quote a title in its own language (`titleLanguage`). A machine translation is not the record text.

## 5. Pacing, privacy, limits

- **Pacing.** Keep one request in flight and work sequentially. Do not crawl, prefetch or enumerate a repository, collection or document. Download an image or file only for the page chosen.
- **429.** Stop issuing calls and honour `Retry-After`. If there is none, retry at most three times with backoff of 1, 2 and 4 s. Never retry a 409 or 422 automatically.
- **403.** A platform 403 carries a Problem Details `code` and `correlationId`. A 403 without them (a Cloudflare page, `error code: 1010`, or a "Just a moment…" browser check) is a block at the network edge. Do not try to pass the browser check; report the block and offer the MCP or REST route, or ask the user to open the page.
- **Queries.** A query carries only the historical data the question needs: surname, place and years. Never send vault notes, or names and dates of living people. The MCP is anonymous, so never pass a personal token to it and never print one.
- **Licence.** The English terms page (checked 01.12.2026; the Ukrainian text prevails) gives no licence for reuse of catalogue content. Uploaders must hold the rights to what they upload, and grave photos may carry legal restrictions. Save only the fragment needed, with its URL (`archive.md` § Scan files).
- **Last checked.** 20.12.2026, against the MCP server card 3.3.10 (`/.well-known/mcp/server-card.json`) and the site's umbrella skill `openheritage` 3.15.1 (`/.well-known/agent-skills/openheritage/SKILL.md`). Coverage, repository-link and page endpoints were compared with its focused `openheritage-archives` skill 1.12.1 on the same date. The `/uk/agents` page sits behind a browser check and was not read. Recheck tool names and endpoints against the current server card and OpenAPI before relying on them.
