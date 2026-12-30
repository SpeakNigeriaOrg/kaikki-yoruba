// src/lib/changeReport.mjs
//
// What changed since the last release, in words, with a link to each edit.

const DIFF = 'https://en.wiktionary.org/w/index.php';

const definitions = (e) => e.senses.map((s) => s.glosses.join(' › ')).filter(Boolean);
const list = (e, f) => [...(e[f] || []), ...e.senses.flatMap((s) => s[f] || [])].map((x) => x.text).sort();
const PARTS = {
  definitions,
  spelling: (e) => e.canonicalForm?.value,
  'part of speech': (e) => e.pos,
  etymology: (e) => [e.etymologyText, e.etymologyMorphemes.map((m) => [m.form, m.gloss])],
  'link names': (e) => e.etymologyTemplates.filter((t) => ['etymid', 'ety', 'etymon'].includes(t.name)).map((t) => t.args),
  pronunciation: (e) => e.ipa.map((i) => i.ipa),
  examples: (e) => e.senses.flatMap((s) => s.examples.map((x) => [x.text, x.translation])),
  labels: (e) => e.senses.map((s) => s.tags),
  synonyms: (e) => list(e, 'synonyms'),
  'derived and related words': (e) => [list(e, 'derivedTerms'), list(e, 'relatedTerms')],
  'dialect table': (e) => e.dialectSynonyms.map((d) => [d.sourcePage, d.groups]),
};

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const say = (e) => `**${e.canonicalForm?.value || e.headword}** (${e.pos}) ${definitions(e)[0] || 'no definition'}`;
const page = (e) => e.provenance.page || e.headword;

function editLink(now, before) {
  const title = encodeURIComponent(page(now));
  const from = before?.provenance.revision;
  const to = now.provenance.revision;
  if (!to) return `${DIFF}?title=${title}`;
  return from && from !== to ? `${DIFF}?title=${title}&diff=${to}&oldid=${from}` : `${DIFF}?title=${title}&oldid=${to}`;
}

export function reportChanges({ entries, previous, renamed, added, gone, health, extraction = {}, source = {} }) {
  const before = new Map(previous.map((e) => [e.id, e]));
  const changed = [];
  for (const e of entries) {
    const old = before.get(e.id);
    if (!old) continue;
    const parts = Object.keys(PARTS).filter((k) => !same(PARTS[k](old), PARTS[k](e)));
    if (parts.length) changed.push({ id: e.id, page: page(e), parts, link: editLink(e, old), entry: e, old });
  }
  const lines = [
    `# What changed`,
    '',
    source.newestEdit ? `Wiktionary as of ${source.newestEdit} (monthly dump ${source.dump}, daily changes to ${source.daily?.at(-1)}).` : '',
    '',
    `${entries.length} entries: ${added.length} new, ${gone.length} gone, ${changed.length} changed, ${renamed.length} kept their id through an edit that would have changed it.`,
    '',
  ];
  const section = (title, items) => items.length && lines.push(`## ${title}`, '', ...items.map((i) => `- ${i}`), '');
  if (health) {
    section('Totals that moved', Object.keys(health.now).filter((k) => health.now[k] !== health.before[k]).map((k) => `${k}: ${health.before[k]} → ${health.now[k]}`));
  }
  section(
    'Pages read at an older revision, because the newest edit removed most of the entry within the last three days',
    (extraction.held || []).map((t) => `[${t}](${DIFF}?title=${encodeURIComponent(t)}&action=history)`)
  );
  section('Pages kept from the last release, because this one could not read them', (extraction.kept || []).map((t) => `${t}: ${(extraction.problems || {})[t] || (extraction.templateFailures || {})[t] || ''}`));
  section('Pages with two Yoruba sections', (extraction.doubled || []).map((t) => `[${t}](${DIFF}?title=${encodeURIComponent(t)})`));
  section('New', added.map((e) => `${say(e)} [page](${editLink(e)})`));
  section('Gone', gone.map((e) => say(e)));
  section(
    'Kept their id',
    renamed.map((r) => `\`${r.id}\` was called \`${r.was}\`, now \`${r.now}\``)
  );
  section('Changed', changed.map((c) => `${say(c.entry)}: ${c.parts.join(', ')} [edit](${c.link})`));
  return { markdown: lines.join('\n'), changed };
}
