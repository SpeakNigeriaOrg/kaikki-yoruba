// src/lib/normalizer.mjs
//
// Lifted from yorubadict's build/lib/normalizer.mjs (Stage 2: converts one
// raw Kaikki record into one canonical lexical entry), extended with fields
// yorubadict's own normalizer didn't originally keep but downstream
// consumers need:
//   - etymologyTemplates: raw etymology_templates, kept unfiltered - needed
//     by yoruba_student_dict_platform's componentCandidates derivation.
//   - senses[].altOf: raw alt_of, needed to derive altOfTargets
//     (cross-reference following) the same way.
//   - etymologyMorphemes: unlike the two above, this ISN'T raw passthrough -
//     it's the corrected per-morpheme extraction (which template names
//     count, per-morpheme bound/free filtering) originally built and fixed
//     in yorubadict's own normalizer.mjs. Both yorubadict's independent copy
//     and yoruba_student_dict_platform's separate TS port shared the same
//     two bugs (missing af/affix/prefix, an all-or-nothing hyphen check)
//     until this was fixed once, here - see README for the full rationale
//     on why this crossed the line from "raw preservation" to "shared
//     derivation," while the cross-entry RESOLUTION of these morphemes
//     (which specific entry a free morpheme's spelling matches) still
//     happens in morphemeResolution.mjs, not here.
// Every inferred value still records its inference method, confidence, and
// the original source value - original data is never discarded, only
// supplemented.

import { allForms } from './orthography.mjs';
import { classifyRelationList, EMPTY_MARKERS } from './relationDebris.mjs';

// Templates whose numeric args decompose a word into its constituent
// morphemes. "af"/"affix"/"prefix" were previously excluded entirely on
// the assumption they only ever mark a single bound prefix - real data
// disproves that: of 1,043 real af/affix templates in the corpus, 100%
// have 2+ numeric args, and 388 (37%) have 3-6, mixing bound prefixes
// with several free-standing real words (e.g. àmọ̀tẹ́kùn = à- + mọ̀ + tó +
// tó + ẹkùn). Cross-language templates (cog/bor/inh/der/doublet/calque)
// are excluded by design - their numeric arg is a language code, not a
// Yoruba word - and non-decomposition relations (clipping, etymid, etc.)
// are simply not in this set. Originally built and fixed in yorubadict's
// build/lib/normalizer.mjs; ported here so both consumers get the
// correction without re-deriving it independently (see README).
const MORPHEME_TEMPLATE_NAMES = new Set([
  'compound', 'com', 'compound+', 'reduplication', 'blend',
  'af', 'affix', 'prefix',
]);

// {{reduplication}} does NOT follow the multi-term shape the rest of that set
// does, and reading it as if it did was corrupting every one of the 93 in the
// corpus. Per Wiktionary's own template documentation it takes ONE term:
//
//   |1=  language code
//   |2=  the term this word was reduplicated from
//   |3=  alternate display text for that same term (NOT a second morpheme)
//   |4=  a gloss, also spellable as |t=  (NOT a third morpheme)
//
// Read as a multi-term template that meant: wówó "mushroom"
// ({{reduplication|yo|wó|wó|t=to crumble, to break}}) decomposed into two
// identical "wó" morphemes with their gloss dropped, because the gloss was
// looked up as t1; and dáadáa ({{reduplication|yo|dáa||4=to be good}})
// produced a morpheme whose *form* was the English string "to be good".
// Kaikki's own rendered `expansion` confirms the single-term reading:
// "Reduplication of wó (“to crumble, to break”)".
//
// Losing those glosses mattered beyond the display: gloss overlap is the only
// signal that picks between identically-spelled roots, and reduplications are
// exactly where several compete (gbígbá is listed under all five gbá verbs).
const SINGLE_TERM_MORPHEME_TEMPLATES = new Set(['reduplication']);

/** Extracts every morpheme a word's etymology_templates decompose it
 * into, tagging each as bound (a grammatical prefix/suffix like à-, ẹ- -
 * never an independent word) or free (a real word, potentially already in
 * this dictionary). This is a PER-MORPHEME filter, not per-template: a
 * template mixing one bound prefix with several free words (the common
 * real shape for af/affix) keeps all its free morphemes rather than
 * discarding the whole template because of the one bound one. */
function extractEtymologyMorphemes(record) {
  const templates = Array.isArray(record.etymology_templates) ? record.etymology_templates : [];
  const morphemes = [];
  // Which decomposition each morpheme came from. A page can record more than
  // one way of breaking the same word down - 81 in the corpus do - and they
  // are alternatives, not parts of a single longer analysis. nìtorí is
  // ní + ìtorí *or* ní + ti + orí; mùwé is mọ̀ + ùwé in Èkìtì/Oǹdó *or*
  // mù + ùwé in Ìjẹ̀bú. Returned flat, they read as one four-part word
  // ("mọ̀ + ùwé + mù + ùwé"), which is not a thing anyone said. Consumers
  // need the grouping to render them as the alternatives they are, and it
  // has to come from here: it is only knowable while the templates are being
  // walked, and re-deriving it downstream would mean copying these rules.
  let analysis = -1;
  for (const t of templates) {
    if (!MORPHEME_TEMPLATE_NAMES.has(t.name)) continue;
    const args = t.args || {};
    if (args['1'] !== 'yo') continue;
    analysis += 1;

    // Single-term templates: one morpheme, arg 3 being display text for the
    // same term rather than another of them. Preferred over arg 2 when it's
    // present and non-empty, since an editor who bothered to supply it
    // usually did so to give the properly-toned form.
    if (SINGLE_TERM_MORPHEME_TEMPLATES.has(t.name)) {
      const form = args['3'] || args['2'];
      if (!form) continue;
      morphemes.push({
        form,
        gloss: args.t || args['4'] || null,
        bound: form.startsWith('-') || form.endsWith('-'),
        analysis,
        analysisTemplate: t.name,
      });
      continue;
    }

    const numericKeys = Object.keys(args)
      .filter((k) => /^\d+$/.test(k) && k !== '1')
      .sort((a, b) => Number(a) - Number(b));
    numericKeys.forEach((key, i) => {
      const form = args[key];
      if (!form) return;
      // Glosses are keyed by POSITION in the content-morpheme sequence
      // (t1, t2, ...), not by the raw arg number - confirmed against real
      // data: àmọ̀tẹ́kùn's 5 morphemes are args 2-6, but their glosses are
      // t1-t5 (one per morpheme, in order), not t2-t6.
      const gloss = args[`t${i + 1}`] || null;
      morphemes.push({
        form,
        gloss,
        bound: form.startsWith('-') || form.endsWith('-'),
        analysis,
        analysisTemplate: t.name,
      });
    });
  }
  return morphemes;
}

function pickCanonicalForm(record) {
  const forms = Array.isArray(record.forms) ? record.forms : [];
  const tagged = forms.find((f) => Array.isArray(f.tags) && f.tags.includes('canonical'));

  if (tagged) {
    return {
      value: tagged.form,
      inferenceMethod: 'explicit_canonical_tag',
      confidence: 1.0,
      originalValue: record.word,
    };
  }

  // Fallback: no explicit canonical tag (common for "character"/letter
  // entries and some function words). Use the raw headword itself.
  return {
    value: record.word,
    inferenceMethod: 'fallback_headword',
    confidence: 0.5,
    originalValue: record.word,
  };
}

function extractAltForms(record, canonicalValue) {
  const forms = Array.isArray(record.forms) ? record.forms : [];
  return forms
    .filter((f) => f.form && f.form !== canonicalValue)
    .map((f) => ({ form: f.form, tags: f.tags || [] }));
}

function extractIpa(record) {
  const sounds = Array.isArray(record.sounds) ? record.sounds : [];
  return sounds
    .filter((s) => s.ipa)
    .map((s) => ({ ipa: s.ipa, tags: s.tags || [], note: s.note || null }));
}

// Wiktionary attaches relation lists to individual DEFINITIONS as often as to
// the word as a whole, and until this was added only the entry-level ones were
// read. The sense-level lists were the overwhelming majority of the data:
//
//   sense synonyms         6,064 items on 2,664 senses / 2,062 headwords
//   sense derived          2,814        entry-level equivalent:   661 records
//   sense related          1,888                                  169 records
//   sense antonyms           112                                    0 records
//   sense coordinate_terms   101
//   sense hyponyms            95
//   sense hypernyms           10
//
// 11,084 items, against 57 entry-level synonym records - of which 55 were
// flattened table text, leaving exactly two real ones in the whole dictionary.
// So yorubadict shipped a Synonyms section that rendered for 2 of 6,272 entries
// and an Antonyms section that never rendered at all, while the words a reader
// wanted sat one level down in the source the entire time.
//
// The source keys are mapped onto the entry-level NAMES (derived ->
// derivedTerms, and so on) so a consumer can drive resolution and rendering
// from one field list instead of carrying two vocabularies for one concept.
const SENSE_RELATION_FIELDS = {
  synonyms: 'synonyms',
  antonyms: 'antonyms',
  derived: 'derivedTerms',
  related: 'relatedTerms',
  coordinate_terms: 'coordinateTerms',
  hyponyms: 'hyponyms',
  hypernyms: 'hypernyms',
};

/** The names those lists carry on a normalized sense, in render order.
 *
 * Exported so a consumer resolves and renders them from this list rather than
 * hardcoding its own copy - which is how the entry level ended up with three
 * fields nobody had ever wired up. */
export const SENSE_RELATION_FIELD_NAMES = Object.values(SENSE_RELATION_FIELDS);

// `senseRelation` is extractRelationList bound to this record's markers and
// drop reporter - passed in rather than rebuilt here so the table-text verdict
// is the same code at both levels. See normalizeRecord.
function extractSenses(record, senseRelation) {
  const senses = Array.isArray(record.senses) ? record.senses : [];
  return senses.map((sense, senseIndex) => {
    const out = {
      id: sense.id || null,
      glosses: sense.glosses || [],
      rawGlosses: sense.raw_glosses || sense.glosses || [],
      tags: sense.tags || [],
      examples: (sense.examples || []).map((ex) => ({
        text: ex.text || null,
        translation: ex.translation || ex.english || null,
      })),
      // Bare link strings wiktextract emits per sense. Kept raw; nothing
      // resolves them, and nothing renders them as links.
      links: (sense.links || []).map((l) => (Array.isArray(l) ? l[0] : l)),
      // Raw Kaikki cross-reference data ("this sense is an inflected/
      // alternative form of X") - not extracted by yorubadict's original
      // normalizer, added for yoruba_student_dict_platform's altOfTargets
      // derivation (see generate_diagnostics.py's resolve_definition_source,
      // which follows this one hop to find the real defining record).
      altOf: (sense.alt_of || []).map((a) => ({ word: a.word || null, extra: a.extra || null })),
    };

    // Every field is emitted even when empty, matching examples/altOf above:
    // the artifact is a contract read by two consumers, and `sense.synonyms
    // .length` should not need a guard on the other side. yorubadict's browser
    // artifact drops the empty ones on its way out, where size is what matters.
    //
    // A sense list is classified and dropped whole exactly as an entry-level
    // one is, because the table-text verdict is a property of the list rather
    // than of any item in it - see relationDebris.mjs. That filter removes
    // 1,738 items here, including the ẹṣin "horse" list, where variety names,
    // family names and a bare "-" placeholder arrive as peer items alongside
    // real terms.
    for (const [sourceKey, field] of Object.entries(SENSE_RELATION_FIELDS)) {
      out[field] = senseRelation(sense[sourceKey], field, senseIndex);
    }
    return out;
  });
}

// Raw Kaikki etymology-template data ("this word's etymology section cites
// these templates, e.g. {{compound|yo|...}}") - not extracted by
// yorubadict's original normalizer, added for yoruba_student_dict_platform's
// componentCandidates derivation (see generate_kaikki_lexicon.py's
// extract_component_candidates, which filters these same templates by name
// and by args['1'] === 'yo'). Kept raw and unfiltered here - the filtering
// itself is project-specific derivation, not shared normalization.
function extractEtymologyTemplates(record) {
  const templates = Array.isArray(record.etymology_templates) ? record.etymology_templates : [];
  return templates.map((t) => ({ name: t.name || null, args: t.args || {} }));
}

// A relation list is either a list of terms or the text of a rendered table -
// never a mix. classifyRelationList decides which (see relationDebris.mjs for
// why the decision is made per list rather than per item); table text is
// dropped whole, because the data it mangles is imported from source instead
// by dialectSynonyms.mjs.
//
// `english` and `translation` are the same string in all 2,065 items that
// carry both, so the fallback is belt-and-braces rather than a real choice.
// `lang`/`langCode` matter: 311 of 315 descendants are not Yoruba (English
// "dodo", Nigerian Pidgin "werey"), and dropping the language made them render
// as though they were.
function extractRelationList(list, markers, onTableText) {
  if (!Array.isArray(list)) return [];

  const verdict = classifyRelationList(list, markers);
  if (verdict.isTableText) {
    if (onTableText) onTableText(verdict);
    return [];
  }

  const results = [];
  for (const item of list) {
    if (!item || typeof item.word !== 'string' || !item.word.trim()) continue;
    results.push({
      type: 'term',
      text: item.word.trim(),
      english: item.english || item.translation || null,
      lang: item.lang || null,
      langCode: item.lang_code || null,
      roman: item.roman || null,
    });
  }

  return results;
}

let idCounter = 0;

const firstSenseId = (record) =>
  (Array.isArray(record.senses) ? record.senses : []).find((s) => s.id)?.id ?? null;

// Reads the RAW record rather than the normalized senses, so the id is
// available before extractSenses runs. That ordering matters: extractSenses now
// needs a reporter closure that names the entry it is reporting about, and the
// closure needs the id. The two look mutually dependent and are not - the only
// thing this ever read out of a normalized sense was `id`, which extractSenses
// copies across verbatim as `sense.id || null`, so both spellings pick the same
// sense and produce the same string.
function deriveEntryId(record) {
  // The first sense's id: source-derived, and free of our own spelling
  // decisions. Not stable - see carryIds.mjs, which makes it so.
  const id = firstSenseId(record);
  if (id) return id;

  // Fallback for records with no sense id at all (shouldn't normally
  // happen with Kaikki data, but the pipeline must not crash on it).
  idCounter += 1;
  const slug = (record.word || 'unknown')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-');
  return `generated-${slug}-${record.pos || 'x'}-${idCounter}`;
}

export function normalizeRecord(record, index, options = {}) {
  const canonicalForm = pickCanonicalForm(record);
  const id = deriveEntryId(record);

  const markers = options.markers || EMPTY_MARKERS;
  const relation = (list, field) =>
    extractRelationList(list, markers, (verdict) => options.onTableText?.({ id, field, ...verdict }));
  // `field` stays index-free ("sense synonyms", not "sense synonyms[3]") because
  // normalize.mjs tallies drops by field name for its one-line summary; folding
  // the index into the label would turn that line into hundreds of buckets. The
  // index rides along as its own key for anyone who wants it.
  const senseRelation = (list, field, senseIndex) =>
    extractRelationList(list, markers, (verdict) =>
      options.onTableText?.({ id, field: `sense ${field}`, senseIndex, ...verdict })
    );
  const senses = extractSenses(record, senseRelation);

  const entry = {
    id,
    headword: record.word,
    lang: record.lang || null,
    langCode: record.lang_code || null,
    pos: record.pos || null,
    etymologyNumber: record.etymology_number || null,
    etymologyText: record.etymology_text || null,
    etymologyTemplates: extractEtymologyTemplates(record),
    etymologyMorphemes: extractEtymologyMorphemes(record),
    canonicalForm,
    altForms: extractAltForms(record, canonicalForm.value),
    ipa: extractIpa(record),
    senses,
    derivedTerms: relation(record.derived, 'derivedTerms'),
    relatedTerms: relation(record.related, 'relatedTerms'),
    synonyms: relation(record.synonyms, 'synonyms'),
    antonyms: relation(record.antonyms, 'antonyms'),
    descendants: relation(record.descendants, 'descendants'),
    // Small (33/14/19 items across 15/3/1 records) and dropped until now for no
    // reason beyond never having been listed. Named the same as their
    // sense-level counterparts so one field list drives both levels.
    coordinateTerms: relation(record.coordinate_terms, 'coordinateTerms'),
    hyponyms: relation(record.hyponyms, 'hyponyms'),
    hypernyms: relation(record.hypernyms, 'hypernyms'),
    forms: allForms(canonicalForm.value),
    provenance: {
      source: record.source ? 'wiktionary' : 'kaikki',
      sourceLineIndex: index,
      // What the extraction calls this entry, before carryIds.mjs gives it the
      // id it is published under. Next week's build compares against this.
      wiktextractId: firstSenseId(record),
      // The page and revision it was read from: page, pageId, revision, edited,
      // and held when an older revision was read on purpose (extract/extract.py).
      ...(record.source || {}),
    },
    // Which dialect tables the page shows on this entry or one of its meanings.
    // Consumed and removed by attachDialectSynonyms.
    dialectTables: [record, ...(record.senses || [])].flatMap((o) => o.dialect_tables || []),
  };

  return entry;
}


export function normalizeRecords(records, options = {}) {
  return records.map((record, i) => normalizeRecord(record, i, options));
}
