import assert from 'node:assert/strict';
import { test } from 'node:test';

import { carryIds } from './carryIds.mjs';

let n = 0;
const entry = (o = {}) => {
  const id = o.id || `en-x-yo-noun-${String((n += 1)).padStart(8, '0')}`;
  return {
    id,
    headword: 'ile',
    canonicalForm: { value: 'ilé' },
    pos: 'noun',
    etymologyText: 'From Proto-Yoruboid.',
    etymologyTemplates: o.name ? [{ name: 'etymid', args: { 1: 'yo', 2: o.name } }] : [],
    provenance: { wiktextractId: id },
    ...o,
    senses: (o.definitions || ['house, home']).map((g, i) => ({ id: i ? `${id}s${i}` : id, glosses: [g], examples: [] })),
  };
};
const carried = (was, now) => {
  const r = carryIds([now], [was]);
  return now.id === was.id && r.renamed.length === 1;
};

test('a reworded definition keeps its id, on the entry and on its first meaning', () => {
  const was = entry();
  const now = entry({ definitions: ['house, home, building'] });
  assert.ok(carried(was, now));
  assert.equal(now.senses[0].id, was.id);
});

test('a corrected part of speech, a senseid and a moved page keep it too', () => {
  assert.ok(carried(entry(), entry({ pos: 'adv' })));
  assert.ok(carried(entry(), entry({ id: 'en-ile-yo-noun-yo:house' })));
  assert.ok(carried(entry({ headword: 'i/languages M to Z' }), entry({ headword: 'i' })));
  assert.ok(carried(entry(), entry({ headword: 'uli' })));
});

test('two different words on one page are never joined', () => {
  assert.ok(!carried(entry(), entry({ definitions: ['to go'] })));
  assert.ok(!carried(entry(), entry({ canonicalForm: { value: 'ilẹ̀' }, definitions: ['house, home, land'] })));
  assert.ok(!carried(entry({ pos: 'verb', definitions: ['to be red'] }), entry({ definitions: ['red'] })));
  assert.ok(!carried(entry({ name: 'house' }), entry({ name: 'home', definitions: ['house, home, building'] })));
});

test('a definition whose first meaning was deleted goes to a person: its address may not fit', () => {
  assert.ok(!carried(entry({ definitions: ['contextually', 'a name'] }), entry({ definitions: ['a name'] })));
});

test('two candidates are a question, unless their names answer it', () => {
  const pair = (names = []) => [
    entry({ definitions: ['house, home'], name: names[0] }),
    entry({ definitions: ['house, home, clan'], name: names[1] }),
  ];
  const now = (name) => entry({ definitions: ['house, home, clan, family'], name });
  assert.equal(carryIds([now()], pair()).renamed.length, 0);
  const was = pair(['house', 'clan']);
  const e = now('clan');
  carryIds([e], was);
  assert.equal(e.id, was[1].id);
});

test('an id survives a second edit, a week later', () => {
  const first = entry();
  const second = entry({ definitions: ['house, home, building'] });
  carryIds([second], [first]);
  const third = entry({ definitions: ['house, home, building, dwelling'] });
  carryIds([third], [second]);
  assert.equal(third.id, first.id);
});

test('a new word does not take an id that is in use', () => {
  const was = entry({ id: 'en-ile-yo-noun-AAAAAAAA' });
  was.provenance.wiktextractId = 'en-ile-yo-noun-BBBBBBBB';
  const same = entry({ id: 'en-ile-yo-noun-BBBBBBBB' });
  const fresh = entry({ id: 'en-ile-yo-noun-AAAAAAAA', definitions: ['something else'] });
  carryIds([same, fresh], [was]);
  assert.equal(same.id, 'en-ile-yo-noun-AAAAAAAA');
  assert.equal(fresh.id, 'en-ile-yo-noun-AAAAAAAA-2');
});
