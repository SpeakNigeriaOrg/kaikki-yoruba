# kaikki-yoruba

Shared Kaikki/Wiktionary normalization for Yoruba - one canonical artifact
feeding two sibling projects, [`yorubadict`](../yorubadict) (a static
dictionary website) and
[`yoruba_student_dict_platform`](../yoruba_student_dict_platform) (a
curation platform for a student dictionary/curriculum, cross-checked
against Kaikki as a reference source).

## What this is, in plain terms

Wiktionary pages are written in wiki markup.
[wiktextract](https://github.com/tatuylonen/wiktextract) reads that markup and
gives one JSON object per dictionary entry, in a text file with one entry per
line (**JSONL**). Every Monday this repo downloads Wiktionary, runs wiktextract
over the Yoruba on it - about 4,900 pages and 6,300 entries - and publishes the
result.

Until December 2026 that file came ready-made from [Kaikki](https://kaikki.org),
the site run by wiktextract's authors, which is where this repo gets its name.
Kaikki has no schedule: its English data stopped at the October 1 snapshot, and
nothing here noticed for two months. It is still the same software and the same
file format, so "Kaikki" in the code and below means "wiktextract's output".

But Kaikki's raw JSON is still messy and inconsistent in places - a word's
"real" spelling isn't always tagged the same way twice, cross-references
point at other words by plain text rather than a stable link, and useful
data is scattered across differently-shaped fields depending on the entry.
**"Normalizing" here means taking each of those raw, inconsistent records
and rewriting it into one predictable, consistent shape** - same fields,
same structure, every time - that other code can rely on without needing
to know Kaikki's own quirks. Concretely, for one real (abbreviated) example,
the raw Kaikki record for the letter "A":

```json
{
  "word": "A", "pos": "character", "lang_code": "yo",
  "forms": [{"form": "a", "tags": ["lowercase"]}],
  "sounds": [{"ipa": "/a/", "tags": ["phoneme"]}],
  "senses": [{"glosses": ["The first letter of the Yoruba alphabet..."], "tags": ["letter", "uppercase"]}]
}
```

becomes this repo's normalized entry:

```json
{
  "id": "en-A-yo-character-9n~aNY1j",
  "headword": "A",
  "lang": "Yoruba", "langCode": "yo", "pos": "character",
  "canonicalForm": { "value": "A", "inferenceMethod": "fallback_headword", "confidence": 0.5, "originalValue": "A" },
  "altForms": [{ "form": "a", "tags": ["lowercase"] }],
  "ipa": [{ "ipa": "/a/", "tags": ["phoneme"], "note": null }],
  "senses": [{ "glosses": ["The first letter of the Yoruba alphabet..."], "tags": ["letter", "uppercase"], "examples": [], "altOf": [],
               "synonyms": [], "antonyms": [], "derivedTerms": [], "relatedTerms": [],
               "coordinateTerms": [], "hyponyms": [], "hypernyms": [] }],
  "derivedTerms": [], "relatedTerms": [], "synonyms": [], "antonyms": [], "descendants": [],
  "etymologyMorphemes": [],
  "usedInCompounds": [],
  "forms": { "exact": "A", "toneInsensitive": "a", "orthographyInsensitive": "a" }
}
```

("A" has no etymology template, so both new fields are empty here - a word
like `àmọ̀tẹ́kùn` ("leopard") has a real, fully-resolved
`etymologyMorphemes`: `[{"form":"à-","gloss":"nominalizing prefix","bound":true,"resolved":false,"entryIds":[]}, {"form":"mọ̀","gloss":"to know","bound":false,"resolved":true,"entryIds":["en-mọ-yo-verb-Vk7G5aRj"]}, ...]` -
see "Etymology-morpheme resolution" below.)

Same information, but now every entry - no matter how Kaikki happened to
record it - has the same fields in the same shape, with every inferred
value (like `canonicalForm` here, since this record had no explicit
"canonical" tag to go on) recording *how* it was inferred, not just the
result.

### Final result: format and location

The output of a run is two files:
- **`entries.json`** - the actual dictionary data: a single JSON object
  keyed by entry id, one normalized entry (shaped like the example above)
  per Kaikki record. Currently ~7 MB for all 6,273 Yoruba entries.
- **`metadata.json`** - a small summary of the run itself: when it ran,
  how many entries, how many parse errors, and a content hash (so a
  consumer can tell whether the data actually changed since last time).

**Neither file lives in this repo's git history** - they're build output,
regenerated fresh every run. Instead, each run of the scheduled workflow
publishes them as the two file attachments on a new **GitHub Release**
(visible under this repo's "Releases" on GitHub, one release per run,
tagged `build-<run number>`). That's where the actual current data lives -
`yorubadict` and `yoruba_student_dict_platform` are each meant to download
the latest release's files, not clone this repo's history.

## Why this exists

Both projects had their own independent Kaikki-processing pipeline, both
built from the *identical* raw extract (`dictionary-Yoruba.jsonl`,
confirmed byte-identical between the two repos, md5
`888149f2319f6b3087085d9c5613aa9e`), and both manual with no refresh
cadence - neither had ever actually been refreshed. Designing server-side
verification for one of `yoruba_student_dict_platform`'s decisions (whether
a curator's "adopt Kaikki's spelling" choice actually matches real Kaikki
data) surfaced this, and made clear the right fix was shared, not
platform-only.

## What this repo owns - and deliberately does not

This repo is **mostly** Stage 1+2: **parse** raw Kaikki JSONL, **normalize**
into one canonical entry per record (the example above), plus one
deliberate, narrow exception (etymology-morpheme resolution, below) that
crossed the line from raw preservation into shared derivation.

The normalizer here is lifted close to verbatim from `yorubadict`'s own
`build/lib/{parser,normalizer}.mjs` (functional code unchanged, only
comments differ - `git diff --ignore-blank-lines` against those files
shows only the header comments differing) - it was already the fuller,
less-opinionated of the two projects' shapes (dialect/archaic senses kept
and tagged rather than dropped, full etymology text/IPA/examples kept,
relation types beyond just morphological components), so it's the natural
shared foundation. Extended with a few additions:

- `etymologyTemplates: [{name, args}]` per entry - raw `etymology_templates`,
  needed downstream for `yoruba_student_dict_platform`'s
  `componentCandidates` (etymological decomposition) derivation. Raw and
  unopinionated - preserving a Kaikki field that existed in the source data
  but neither pipeline was reading, not new derived semantics.
- `senses[].altOf: [{word, extra}]` - raw `alt_of`, needed downstream for
  `yoruba_student_dict_platform`'s `altOfTargets` (cross-reference
  following) derivation. Same as above, raw preservation only.
- **`senses[].{synonyms,antonyms,derivedTerms,relatedTerms,coordinateTerms,
  hyponyms,hypernyms}`** - Wiktionary attaches relation lists to individual
  definitions at least as often as to the word as a whole, and only the
  entry-level ones were being read. The sense-level lists are most of the
  data: 6,064 synonym items on 2,062 headwords against 57 entry-level
  synonym records, plus derived (2,814), related (1,888), antonyms (112 -
  against **zero** at entry level), coordinate terms (101), hyponyms (95)
  and hypernyms (10). 11,084 items, reaching neither consumer.

  Raw preservation, like the two above: the same `extractRelationList` runs
  per sense per field, so the item shape and the table-text verdict are one
  implementation across both levels, and cross-entry *resolution* stays
  downstream where it always was. Source keys are mapped onto the
  entry-level names (`derived` → `derivedTerms`) so a consumer can drive
  resolution and rendering from one field list;
  `SENSE_RELATION_FIELD_NAMES` is exported for that. The entry-level
  `coordinate_terms`/`hyponyms`/`hypernyms` are now extracted too - they
  were in the source and simply never listed.
- `etymologyMorphemes`/`usedInCompounds` - **not** raw preservation; see
  the next section.

Everything else each project does *with* this data stays in that project,
not here, because each already has its own working, tested logic that
doesn't need to become "shared" just because the input does:

- `yorubadict`'s reciprocal relationship synthesis (across `derivedTerms`/
  `relatedTerms`/`synonyms`/`antonyms`/`descendants`), validation reporting,
  and BM25 search-index building (`build/lib/{relationships,validator,
  search-index}.mjs`) - unchanged, retargeted to consume this repo's
  canonical artifact instead of running its own parser/normalizer first.
- `yoruba_student_dict_platform`'s reciprocal synthesis from `derivedTerms`,
  `altOfTargets` (from `altOf`), `standardForms` filtering (from
  `altForms`/tags), and dialect-sense exclusion - its own downstream
  ingestion step (`ingest/`), reusing the *existing* Python filtering logic
  (`generate_kaikki_lexicon.py`), retargeted to read this canonical shape
  instead of raw Kaikki records. `componentCandidates` extraction
  specifically now reads this repo's own `etymologyMorphemes` (below)
  instead of independently re-deriving it.

## Etymology-morpheme resolution - the one exception to "Stage 1+2 only"

Yorùbá habitually builds larger words out of smaller ones -
`àmọ̀tẹ́kùn` ("leopard") decomposes to `à-` + `mọ̀` ("to know") + `tó`
("that") + `tó` ("is equal to, similar to") + `ẹkùn` ("leopard"). Both
downstream consumers need this, and both had independently built - and
both left buggy in the same two ways - their own extraction of it:
`yoruba-student-dict/scripts/generate_kaikki_lexicon.py`'s
`extract_component_candidates` and its TypeScript port,
`yoruba_student_dict_platform/ingest/src/deriveSenses.ts`'s
`deriveComponentCandidateForms`, both (a) only recognized template names
`compound`/`com`/`compound+`/`reduplication`/`blend` - wholesale excluding
`af`/`affix`/`prefix`, even though real data shows 100% of `af`/`affix`
templates have 2+ numeric args, many mixing one bound prefix with several
genuine free-standing words (`àmọ̀tẹ́kùn`'s own template is named `af`) -
and (b) discarded an *entire* template's words if even one was hyphenated
(a bound prefix), rather than filtering just that one out. `yorubadict`
built and fixed a correct, per-morpheme version of this independently
(`build/lib/normalizer.mjs`'s `extractEtymologyMorphemes`) - this repo now
carries that corrected version (`src/lib/normalizer.mjs`,
`extractEtymologyMorphemes`) so neither downstream consumer has to
re-derive - and re-fix - it separately again.

Because resolving *which* entry a free morpheme's spelling refers to needs
every entry in one place (an entry whose own canonical spelling is `mọ̀`
can only be told apart from one merely sharing the untoned headword `mọ` by
seeing the whole corpus at once), this repo also runs a narrow Stage 3
(`src/lib/morphemeResolution.mjs`) that bakes the *resolved* result
directly into `etymologyMorphemes[].entryIds` in the published
`entries.json` - so nothing downstream needs to re-run this resolution
either, just read the field. Two refinements, both ported from
`yorubadict`'s original fix:

- **Tonal-exact match always wins** over a match that only worked via a
  looser raw-headword/alt-form alias (real corpus impact: 585 of 4,931 free
  morpheme resolutions pick a cross-tone wrong entry without this).
- **Gloss-overlap tiebreak** among true homographs (identical spelling
  *and* tone, e.g. `gbà`'s 3 real senses "to rescue"/"to accept"/"to
  combust") - the candidate whose own glosses share the most words with the
  morpheme's own gloss is preferred.

This stage also synthesizes the reciprocal "used in" direction
(`usedInCompounds`) - if one entry's etymology decomposes to include
another as a free-standing component, the component's own entry gets a
list of every word built from it, derived purely from etymology templates
(unlike a `derivedTerms`-list-based reciprocal, this doesn't depend on
Wiktionary's editors having also filled in a "derived terms" list on the
component's own page - confirmed real example: `mọ̀` "to know" has 34 real
compounds built from it this way).

**What deliberately stays out of this exception**: resolving
`derivedTerms`/`relatedTerms`/`synonyms`/`antonyms`/`descendants` (the
*other* relation types) is not part of this - those still fully belong to
each downstream consumer, since (unlike morphemes) they're consumer-shaped
concerns this repo has no opinion on.

## Reading Wiktionary

`extract/` does what kaikki.org used to do for us, for one language. Nothing runs
on anyone's computer; `.github/workflows/refresh.yml` does all of it.

| Step | What it does |
|---|---|
| `fetch.py` | Downloads the latest finished monthly dump and every daily change file since, from dumps.wikimedia.org. The data is current to noon UTC the day before. The only question put to the wiki itself is which pages were deleted, because no file says. |
| `load.py` | Keeps the templates, the modules and the pages with Yoruba on them, each at its newest revision, in a small database. |
| `extract.py` | Runs wiktextract on the Yoruba section of each page, and only that section, so an edit to another language on the page cannot touch us. |
| `dialects.py` | Writes `data/dialect-synonyms.json`, the source of every dialect table, from the same database. |

Two things differ from Kaikki's output on purpose:

- **Dialect tables are taken out before parsing** and replaced with a mark, so
  their cells are never read as synonyms, the real synonyms beside them survive,
  and we know which entry the page puts each table on.
- **A relation list on an entry with several meanings stays on the entry.**
  Kaikki assigns it to one of the meanings, by a guess.

On the October 1 snapshot, the one Kaikki used, the two gave the same entries,
the same definitions and the same examples.

### When someone edits Wiktionary badly

| What happens | What we do |
|---|---|
| An edit removes most of a page's Yoruba | If it is under three days old, read the revision before it. Nearly all such edits are vandalism, or half of a longer job, and are gone within days. If it still stands next Monday, it is taken. |
| The section moved to another page | Recognised by its definitions, and followed. |
| A page cannot be read, or a template on it fails | Use last week's entries for that page, for four weeks at most. |
| A template breaks everywhere, and a whole kind of content empties | `healthCheck.mjs` counts 16 kinds of content against the last release and stops the run if one falls by more than 3%. The last release stays up. |
| The dumps stop | The run fails if the newest edit is over four days old, or if a day's file is missing. |

A run that stops opens an issue in this repo, and closes it when the next one works.

## Ids that survive an edit

wiktextract names an entry after its page, its part of speech and a hash of its
first definition, so almost any edit renames it. `src/lib/carryIds.mjs` compares
each renamed entry with the last release, and gives it back its old id when it is
plainly the same word: only one thing about it may have changed. All 15 renames
in the first 31 releases come out right.

`id` is therefore stable, and `provenance.wiktextractId` is what wiktextract calls
the entry today. The rule does not settle everything. An entry whose first
definition was replaced outright is published as new, and yorubadict's weekly
sheet asks a person.

There is no ledger to keep: the last release is the record. That is also why a
build refuses to run without it.

## What a release holds

| File | |
|---|---|
| `entries.json` | The dictionary. |
| `metadata.json` | `sourceDate` is the day of the newest Wiktionary edit in the data. |
| `changes.md` | Every entry that is new, gone or changed since the last release, with a link to the edit. |
| `dialect-synonyms.json` | The dialect tables' source. |
| `records.jsonl.gz` | wiktextract's own output, from which next week can take a page it cannot read. |

## Dialect synonyms - imported from source

Expanded and flattened to text, a dialect table is unusable: every caption,
footnote and cell arrives as a separate synonym. So the tables are read from the
modules that generate them:

- **`src/lib/luaLiteral.mjs`** parses the restricted Lua subset those modules use
  (literals only, max table depth 6). A real parser rather than regexes because
  the variety tree's *depth* carries meaning - family > group > variety >
  subdialect > location - and a data page's region key names the leaf.
- **`src/lib/dialectSynonyms.mjs`** turns that into `entry.dialectSynonyms`:
  `[{ gloss, senseId, sourcePage, groups: [{ family, group, varieties: [{ name,
  display, terms: [{ term, gloss, qualifier }], lat, long }] }] }]`. Each goes on
  every entry whose page shows it. One that no page shows is matched by spelling,
  then by definition.
- **`src/lib/relationDebris.mjs`** drops a relation list that still holds a
  table's own caption or headings. It is what is left of the days when that was
  the only defence, and catches a table written by hand or by a new template.

Relation items carry `lang`/`langCode`/`roman`: 311 of 315 `descendants` are not
Yorùbá (English `dodo`, Nigerian Pidgin `werey`).

## Running it

On GitHub: **Actions** → **Refresh the lexicon from Wiktionary** → **Run
workflow**. Turn **publish** off for a trial: nothing is released, and the files
and the list of changes are on the run's page. "Accept a fall in content" is for
a stop by the health check that you have looked into and agree with.

After changing the code, or the versions in `extract/requirements.txt`, do a trial
run first and read its list of changes.

```
npm test                                  # the JavaScript half
python -m unittest discover -s extract    # the Python half
npm run build                             # data/sample.jsonl -> dist/
```
