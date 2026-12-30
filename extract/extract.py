"""Read every Yoruba section with wiktextract and write one JSON record per entry.

usage: python extract.py DIR OUT.jsonl [--last LAST.jsonl.gz] [--only TITLE,TITLE]

The output has the shape of kaikki.org's Yoruba file, which this replaces, with
the same sense ids (see sense_ids), plus three fields kaikki.org has not:

  dialect_tables   on the entry or meaning where the page puts {{dialect synonyms}}
  source           the page, its id, the revision read, and when it was edited
  held             true when an older revision was read on purpose (see hold)
"""
import base64
import collections
import contextlib
import datetime as dt
import gzip
import hashlib
import html
import io
import json
import re
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from wikitextprocessor import Wtp
from wiktextract.config import WiktionaryConfig
from wiktextract.page import parse_page
from wiktextract.template_override import template_override_fns
from wiktextract.wxr_context import WiktextractContext

from pages import HEADING, Lookup, answer_every_page, yoruba_section

TABLE = re.compile(r"\{\{\s*dialect synonyms\s*\|([^{}]*)\}\}")
ASPECTS = re.compile(r"\{\{\s*yo-aspects\s*\}\}")
MARK = re.compile(r"DIALECTTABLE(\d+)")
RELATIONS = ("synonyms", "antonyms", "related", "derived", "hyponyms", "hypernyms", "coordinate_terms", "holonyms", "meronyms", "proverbs", "abbreviations", "troponyms", "instances")
HOLD_HOURS = 72
KEEP_DAYS = 28


FRAME = re.compile(r'<div class="NavFrame"[^>]*>\s*<div class="NavHead"[^>]*>(?P<title>[^\n]*Yoruba varieties[^\n]*)</div>\s*<div class="NavContent"[^>]*>\s*(?P<table>\{\|.*?\n\|\})\s*</div>\s*</div>', re.S)


def typed_table(title, table):
    """A dialect table typed out by hand rather than made by the template, as on
    fifteen pages in 2026. Same columns: family, group, variety, words, with the
    first two spanning rows."""
    plain = lambda s: re.sub(r"'{2,}|\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", lambda m: m[1] or "", s).strip()
    family = group = None
    groups = []
    for row in re.split(r"\n\|-[^\n]*", table)[1:]:
        cells = [re.sub(r'^\s*(?:[\w-]+="[^"]*"\s*)+\|', "", c).strip() for c in re.split(r"\n\|(?!\})", row.removesuffix("\n|}"))[1:]]
        if len(cells) not in (2, 3, 4):
            continue
        if len(cells) == 4:
            family = plain(cells[0])
        if len(cells) >= 3:
            group = plain(cells[-3])
        words = [(m[3] or m[2]).strip() for m in re.finditer(r"\{\{(l|l-self|m)\|yo\|([^{}|]+)(?:\|([^{}|=]*))?[^{}]*\}\}", cells[-1])]
        if not words:
            continue
        if not groups or (groups[-1]["family"], groups[-1]["group"]) != (family, group):
            groups.append({"family": family, "group": group, "varieties": []})
        name = plain(cells[-2])
        groups[-1]["varieties"].append({"name": name, "display": name, "variety": name, "subdialect": None, "lat": None, "long": None, "terms": [{"term": w, "gloss": None, "qualifier": None} for w in words]})
    gloss = re.search(r"\(([^()]*)\)", plain(title))
    return {"gloss": gloss[1] if gloss else None, "groups": groups}


def take_out_tables(text):
    """Swap each generated table for a mark, so that its cells are never read as
    a list of synonyms and its place on the page is kept."""
    tables = []

    def mark(entry):
        tables.append(entry)
        return f"* DIALECTTABLE{len(tables) - 1}"

    def dialect(m):
        args = [a.strip() for a in m[1].split("|")]
        plain = [a for a in args if "=" not in a]
        named = dict(a.split("=", 1) for a in args if "=" in a)
        if len(plain) < 2 or plain[0] != "yo":
            return m[0]
        return mark({"word": plain[1], **({"id": named["id"]} if named.get("id") else {})})

    text = FRAME.sub(lambda m: "\n" + mark({"typed": typed_table(m["title"], m["table"])}) + "\n", text)
    text = ASPECTS.sub(lambda m: mark({"template": "yo-aspects"}), text)
    return TABLE.sub(dialect, text), tables


def put_tables_back(record, tables):
    for owner in [record, *record.get("senses", [])]:
        for field in [k for k, v in owner.items() if isinstance(v, list)]:
            kept = []
            for item in owner[field]:
                m = isinstance(item, dict) and MARK.fullmatch(str(item.get("word", "")))
                if m:
                    owner.setdefault("dialect_tables", []).append(tables[int(m[1])])
                else:
                    kept.append(item)
            if field != "dialect_tables":
                owner[field] = kept
                if not kept:
                    del owner[field]


def translations(section):
    """{word: translation} for each word linked on the page with an explicit
    translation: {{l|yo|ilé ẹjọ́|t=court}} or, in a list, ilé ẹjọ́<t:court>.

    wiktextract reads a relation from its rendered text, where nothing marks
    "court" as a translation, and may take it for a label. A word that is also
    linked without that translation is left out: it could be either.
    """
    given = collections.defaultdict(list)
    for m in re.finditer(r"\{\{(?:l|link)\|yo\|([^{}|]+)((?:\|[^{}|]*)*)\}\}", section):
        t = re.search(r"\|(?:t|4)=([^{}|]+)", m[2])
        given[m[1].strip()].append(t and t[1])
    for m in re.finditer(r"\{\{(?:syn|ant|cot|hyper|hypo|synonyms|antonyms|(?:col|der|rel)[\d-]*u?)\|yo((?:[^{}]|\{\{[^{}]*\}\})*)\}\}", section):
        for arg in re.split(r"\|(?![^\[\]]*\]\])", m[1]):  # not inside [[a|b]]
            word = re.match(r"\s*([^<=]+?)\s*(?:<|$)", arg)
            if word:
                t = re.search(r"<t:([^<>{}]+)>", arg)
                given[word[1]].append(t and t[1])
    clean = lambda t: re.sub(r"'{2,}|\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", lambda m: m[1] or "", html.unescape(t)).strip()
    return {w: clean(ts[0]) for w, ts in given.items() if ts[0] and len(set(ts)) == 1}


def fill_translations(record, given):
    for owner in [record, *record.get("senses", [])]:
        for field in RELATIONS:
            for item in owner.get(field, []):
                if not item.get("english") and item.get("word") in given:
                    item["english"] = item["translation"] = given[item["word"]]


def headword(title):
    """'i/languages M to Z' holds the word i: a long page split by language.
    No Yoruba word has a slash in it."""
    return title.split("/")[0] or title


def hours_since(ts, now):
    return (now - dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 3600


def hold(current, edited, history, now):
    """The revision to read, when the newest should wait: (section, revision, edited).

    An edit that removes most of a page's Yoruba is nearly always vandalism or
    half of a longer job, and is nearly always undone or finished within days.
    So one younger than HOLD_HOURS is passed over in favour of the last revision
    before it. If it still stands at the next build, it is taken.
    """
    if hours_since(edited, now) > HOLD_HOURS:
        return None
    for rev, ts, section in reversed(history):
        if len(section) > 2 * len(current or ""):
            return section, rev, ts
        if hours_since(ts, now) > HOLD_HOURS:
            return None
    return None


def definitions(section):
    return {line for line in section.splitlines() if re.match(r"#[^:*#]", line)}


def moved(section, edited_elsewhere):
    """Whether the definitions a page lost now stand on another page."""
    had = definitions(section)
    return bool(had) and any(len(had & now_there) * 2 > len(had) for now_there in edited_elsewhere)


def last_release(path):
    pages = collections.defaultdict(list)
    if path:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                pages[r["source"]["page"]].append(r)
    return pages


def keep_last(last, today):
    """The last release's entries for a page this build could not read properly,
    or None. Four weeks at most: by then the page has really changed."""
    if not last or last[0]["source"].get("failed"):
        return None  # it was no better then: the page itself is wrong
    since = last[0]["source"].get("keptSince") or today
    if (dt.date.fromisoformat(today) - dt.date.fromisoformat(since)).days > KEEP_DAYS:
        return None
    for r in last:
        r["source"]["keptSince"] = since
    return last


def sense_ids(records):
    """The ids kaikki.org gives: a hash of the meaning's text, or its {{senseid}}
    name, with a digit added for a repeat."""
    seen = set()
    for r in records:
        for s in r.get("senses", []):
            text = ", ".join(sorted(s.get("glosses", [])))
            tail = s["senseid"][0].replace(" ", "_") if s.get("senseid") else base64.b64encode(hashlib.sha256(text.encode()).digest(), b"-~").decode()[:8]
            base = i = f"en-{r['word'].replace(' ', '_')}-yo-{r['pos']}-{tail}"
            n = 0
            while i in seen:
                n += 1
                i = f"{base}{n}"
            seen.add(i)
            s["id"] = i


def onto_only_meaning(record):
    """With one meaning there is no doubt which one a relation list belongs to."""
    if len(record.get("senses", [])) == 1:
        for k in RELATIONS:
            if k in record:
                record["senses"][0][k] = record["senses"][0].get(k, []) + record.pop(k)


ctx = None


def start(folder):
    global ctx
    folder = Path(folder)
    c = WiktionaryConfig(dump_file_lang_code="en", capture_language_codes={"yo"}, capture_translations=True, capture_pronunciation=True, capture_linkages=True, capture_compounds=True, capture_redirects=True, capture_examples=True, capture_etymologies=True, capture_inflections=True, capture_descendants=True, verbose=False, expand_tables=None)
    w = Wtp(db_path=folder / "pages.db", lang_code="en", template_override_funcs=template_override_fns, extension_tags=c.allowed_html_tags, parser_function_aliases=c.parser_function_aliases, quiet=True)
    dump = json.loads((folder / "source.json").read_text())["dump"]
    answer_every_page(Lookup(folder, dump, w.db_conn))
    ctx = WiktextractContext(w, c)


def one_page(job):
    title, section, source = job
    word, w = headword(title), ctx.wtp
    text, tables = take_out_tables(section)
    given = translations(section)
    log = io.StringIO()
    try:
        with contextlib.redirect_stdout(log):
            w.start_page(word)
            records = [r for r in parse_page(ctx, word, text) if r.get("lang_code") == "yo"]
        for r in records:
            put_tables_back(r, tables)
            fill_translations(r, given)
            onto_only_meaning(r)
            r["source"] = source
        problem = None if records else "no entries"
    except Exception as e:  # one broken page must not cost the other five thousand
        records, problem = [], repr(e)[:300]
    # wiktextract prints a template failure and carries on, leaving a hole in the entry.
    failed = [m for m in re.findall(r"ERROR: (LUA error[^\n]*|.*Lua (?:execution|timeout)[^\n]*)", log.getvalue())]
    return title, records, problem, failed[:3]


def main():
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    only = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else None
    db = sqlite3.connect(folder / "pages.db")
    now = dt.datetime.now(dt.timezone.utc)
    pages = {t: (yoruba_section(b), pid, rev, ts) for t, b, pid, rev, ts in db.execute("SELECT p.title, body, page_id, revision, edited FROM pages p JOIN source s USING(title, namespace_id) WHERE namespace_id=0")}
    history = collections.defaultdict(list)
    for t, rev, ts, s in db.execute("SELECT title, revision, edited, section FROM history ORDER BY title, revision"):
        history[t].append((rev, ts, s))

    edited = {t: definitions(pages[t][0]) for t in history if t in pages}

    held, jobs = [], []
    for t in sorted(set(pages) | set(history)):
        section, pid, rev, ts = pages.get(t) or (None, None, None, history[t][-1][1])
        # A section that moved to a subpage of the same word is not missing.
        split = section is None and any(p != t and headword(p) == t for p in pages)
        older = None if split or t not in history else hold(section, ts, history[t], now)
        if older and not moved(older[0], (d for p, d in edited.items() if p != t)):
            section, rev, ts = older
            held.append(t)
        if section and (only is None or t in only):
            jobs.append((t, section, {"page": t, "pageId": pid, "revision": rev, "edited": ts, **({"held": True} if t in held[-1:] else {})}))

    last = last_release(sys.argv[sys.argv.index("--last") + 1] if "--last" in sys.argv else None)
    t0, records, problems, failures, kept = time.time(), [], {}, {}, []
    # An executor rather than a Pool, which waits for ever for a worker that was killed.
    with ProcessPoolExecutor(initializer=start, initargs=(str(folder),)) as pool:
        for n, (t, got, problem, failed) in enumerate(pool.map(one_page, jobs, chunksize=8), 1):
            instead = keep_last(last.get(t), now.date().isoformat()) if problem or failed else None
            if instead:
                kept.append(t)
            elif failed:
                for r in got:
                    r["source"]["failed"] = True
            records += instead or got
            if problem:
                problems[t] = problem
            if failed:
                failures[t] = failed
            if n % 500 == 0:
                print(f"  {n} of {len(jobs)} pages, {time.time() - t0:.0f}s", flush=True)
    records.sort(key=lambda r: r["word"])
    sense_ids(records)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    report = {"pages": len(jobs), "entries": len(records), "held": held, "kept": kept, "doubled": [t for t, s, _ in jobs if len(HEADING.findall(s)) > 1], "problems": problems, "templateFailures": failures}
    out.with_suffix(".report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"{len(records)} entries from {len(jobs)} pages in {time.time() - t0:.0f}s; held back {held}; kept from last release {kept}; {len(problems)} pages unread, {len(failures)} with a failed template")
    # Pages with a Yoruba heading and nothing readable under it exist, a few at a time.
    if len(problems) > max(10, len(jobs) // 100) and not only:
        raise SystemExit(f"too many pages could not be read: {list(problems.items())[:10]}")


if __name__ == "__main__":
    main()
