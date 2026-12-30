import assert from 'node:assert/strict';
import { test } from 'node:test';

import { checkHealth } from './healthCheck.mjs';

const entry = (o = {}) => ({
  id: 'x', ipa: [{ ipa: '/a/' }], altForms: [], etymologyText: 'e', etymologyMorphemes: [], etymologyTemplates: [],
  dialectSynonyms: [], canonicalForm: { inferenceMethod: 'explicit_canonical_tag' },
  senses: [{ glosses: ['g'], tags: [], examples: [], synonyms: [{ text: 's' }] }], ...o,
});
const many = (n, o) => Array.from({ length: n }, () => entry(o));

test('a field emptied everywhere is caught though every entry is there', () => {
  assert.deepEqual(checkHealth(many(1000, { ipa: [] }), many(1000)).fell, ['pronunciations']);
});

test('a week of ordinary editing passes', () => {
  assert.deepEqual(checkHealth(many(995), many(1000)).fell, []);
  assert.deepEqual(checkHealth(many(1040), many(1000)).fell, []);
});
