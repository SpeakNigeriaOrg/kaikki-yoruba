// src/lib/healthCheck.mjs
//
// Is this week's data a week's worth of edits away from last week's, or has
// something broken?
//
// Wiktionary's templates and modules are edited too, and so is the extraction
// software. Either can empty a field across the dictionary without an error
// anywhere: every page still parses, and no word has a pronunciation. The entry
// count cannot see that, so every kind of content is counted, and a fall no
// week of ordinary editing produces stops the release. Last week's stays up.

const COUNTS = {
  entries: () => 1,
  meanings: (e) => e.senses.length,
  definitions: (e) => e.senses.filter((s) => s.glosses.length).length,
  labels: (e) => e.senses.reduce((n, s) => n + s.tags.length, 0),
  examples: (e) => e.senses.reduce((n, s) => n + s.examples.length, 0),
  pronunciations: (e) => e.ipa.length,
  'toned spellings': (e) => (e.canonicalForm?.inferenceMethod === 'explicit_canonical_tag' ? 1 : 0),
  'other spellings': (e) => e.altForms.length,
  etymologies: (e) => (e.etymologyText ? 1 : 0),
  'word parts': (e) => e.etymologyMorphemes.length,
  'etymology names': (e) => e.etymologyTemplates.filter((t) => t.name === 'etymid').length,
  'dialect tables': (e) => e.dialectSynonyms.length,
  ...Object.fromEntries(
    ['synonyms', 'antonyms', 'derivedTerms', 'relatedTerms'].map((f) => [
      f,
      (e) => (e[f] || []).length + e.senses.reduce((n, s) => n + (s[f] || []).length, 0),
    ])
  ),
};

const FALL = 0.03; // of what there was
const SLACK = 15; // a small count may move by a page or two

export function countContent(entries) {
  return Object.fromEntries(
    Object.entries(COUNTS).map(([name, of]) => [name, entries.reduce((n, e) => n + of(e), 0)])
  );
}

/** Every count, before and after, and the ones that fell too far. */
export function checkHealth(entries, previous) {
  const now = countContent(entries);
  const before = countContent(previous);
  const fell = Object.keys(now).filter((k) => before[k] - now[k] > Math.max(SLACK, before[k] * FALL));
  return { now, before, fell };
}
