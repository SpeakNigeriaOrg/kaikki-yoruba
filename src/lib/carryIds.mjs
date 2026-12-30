// src/lib/carryIds.mjs
//
// An entry keeps the id it was first published under.
//
// The extraction names an entry after its page, its part of speech and a hash
// of its first definition, so almost any edit renames it: a reworded definition,
// a corrected part of speech, a {{senseid}}, a page split in two. Here each
// entry the extraction has renamed is compared with last week's release, and
// one that is plainly the same word takes last week's id back. Consumers never
// see the rename. Nothing is written down between weeks: the last release is the
// record.
//
// "Plainly" is a rule, not a score. An edit changes one thing, so one thing may
// differ and the rest must not:
//
//   the definition was edited   same page, spelling and part of speech, and at
//                               least half the words of the old first definition
//                               are still there
//   a name or place changed     a definition identical to the letter, the same
//   (part of speech, page,      spelling, and two of: page, part of speech,
//   senseid)                    etymology text
//
// and it must be the only candidate on both sides, unless the {{etymid}} names
// say which is which. A score that added these up joined 218 pairs of different
// words in a test on 6,876 (pupa "red" and pupa "to be red"), because words on
// one page share a great deal without being one word.
//
// Whatever the rule does not settle is published as new, and yorubadict's weekly
// sheet asks a person. That includes a definition rewritten altogether, on
// purpose: the English word in its address may no longer describe it, and
// yorubadict checks that only for an entry whose id has changed.

const NAMED = new Set(['ety', 'etymon']);
const COMMON = new Set('to be the an of or in on by with for from and is it as at that this one some something someone who which used'.split(' '));

const wordsOf = (text) =>
  new Set(
    String(text || '')
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .split(/[^a-z0-9]+/)
      .filter((w) => w.length > 1 && !COMMON.has(w))
  );

/** What the extraction called this entry, which is what an edit changes. */
export const extractedId = (entry) => entry.provenance?.wiktextractId ?? entry.id;

/** The names an editor gave the etymology section. */
function namesOf(entry) {
  const out = new Set();
  for (const { name, args = {} } of entry.etymologyTemplates || []) {
    if (args['1'] !== 'yo') continue;
    const id = name === 'etymid' ? args['2'] : NAMED.has(name) ? args.id : null;
    if (id) out.add(id.trim());
  }
  return out;
}

function featuresOf(entry) {
  const definitions = (entry.senses || []).map((s) => (s.glosses || []).join(' ')).filter(Boolean);
  return {
    entry,
    page: (entry.headword || '').split('/')[0],
    written: (entry.canonicalForm?.value || entry.headword || '').normalize('NFC'),
    pos: entry.pos,
    names: namesOf(entry),
    etymology: entry.etymologyText || '',
    first: definitions[0] || '',
    firstWords: wordsOf(definitions[0]),
    words: wordsOf(definitions.join(' ')),
  };
}

export function isSameWord(old, now) {
  if (old.written !== now.written) return false;
  // Two names that differ are an editor saying these are different words.
  if (old.names.size && now.names.size && ![...old.names].some((n) => now.names.has(n))) return false;
  const page = old.page === now.page;
  const pos = old.pos === now.pos;
  if (old.first && old.first === now.first) {
    return page + pos + (old.etymology !== '' && old.etymology === now.etymology) >= 2 || (page && old.etymology === now.etymology);
  }
  if (!page || !pos || !old.firstWords.size) return false;
  const kept = [...old.firstWords].filter((w) => now.words.has(w)).length;
  return kept * 2 >= old.firstWords.size;
}

/**
 * @param {object[]} entries   this week's, under the ids the extraction gave
 * @param {object[]} previous  last release's, under the ids they were published by
 * Changes `entries` in place.
 */
export function carryIds(entries, previous) {
  const fresh = entries.map(featuresOf);
  const old = previous.map(featuresOf);
  const match = new Map(); // this week's -> last week's
  const taken = new Set();
  const join = (f, o) => {
    match.set(f, o);
    taken.add(o);
  };

  // Nearly everything: the extraction calls it what it called it last week.
  const byExtracted = new Map(old.map((o) => [extractedId(o.entry), o]));
  for (const f of fresh) {
    const o = byExtracted.get(extractedId(f.entry));
    if (o && !taken.has(o)) join(f, o);
  }

  const arrivals = fresh.filter((f) => !match.has(f));
  const orphans = old.filter((o) => !taken.has(o));
  const pairs = arrivals.flatMap((f) => orphans.filter((o) => isSameWord(o, f)).map((o) => ({ f, o })));
  const named = pairs.filter(({ f, o }) => [...f.names].some((n) => o.names.has(n)));
  for (const candidates of [named, pairs]) {
    const open = candidates.filter(({ f, o }) => !match.has(f) && !taken.has(o));
    for (const { f, o } of open) {
      if (open.filter((p) => p.f === f || p.o === o).length === 1) join(f, o);
    }
  }

  const issued = new Set(previous.map((e) => e.id));
  const renamed = [];
  const added = [];
  for (const f of fresh) {
    const { entry } = f;
    const was = entry.id;
    const o = match.get(f);
    let id = o ? o.entry.id : was;
    if (!o) {
      // A new word must not take over an id another word was published under.
      for (let n = 2; issued.has(id); n += 1) id = `${was}-${n}`;
      issued.add(id);
      added.push(entry);
    } else if (extractedId(o.entry) !== extractedId(entry)) {
      renamed.push({ id, was: extractedId(o.entry), now: extractedId(entry) });
    }
    if (id !== was) {
      entry.id = id;
      // An entry's id is its first sense's id, here as everywhere else.
      for (const s of entry.senses || []) if (s.id === was) s.id = id;
    }
  }
  return { renamed, added, gone: old.filter((o) => !taken.has(o)).map((o) => o.entry) };
}
