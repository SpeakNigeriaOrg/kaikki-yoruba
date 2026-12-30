"""Build the small database the extraction reads: every template and module, and
every page with a Yoruba section, each at its newest revision.

usage: python load.py DIR   (as filled by fetch.py; writes DIR/pages.db)

Three things are kept besides what wiktextract itself needs:

  lookup   where every other page sits in the dump, so that a page a Yoruba entry
           quotes - the glossary, a Hausa etymology, the Arabic word behind that -
           can be read when it is asked for (pages.py). Loading a guessed list
           instead silently shortened etymologies that go more than one step.
  newer    the current text of every page edited since the dump
  history  the Yoruba section of each such page after every edit, with who and
           when, which is what the change report and the hold rule read
"""
import bz2
import collections
import datetime as dt
import html
import json
import os
import re
import sys
import time
import zlib
from array import array
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from wikitextprocessor import Wtp
from wikitextprocessor.dumpparser import add_default_templates
from wikitextprocessor.interwiki import init_interwiki_map
from wiktextract.extractor.en.analyze_template import analyze_template

from pages import key, yoruba_section

LOOKED_UP = {0, 100, 118}  # words, appendices, reconstructions
MODELS = {"wikitext", "Scribunto", "json"}
REV = re.compile(r"<revision>(.*?)</revision>", re.S)


def field(tag, s, default=""):
    m = re.search(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", s, re.S)
    return html.unescape(m[1]) if m else default


def head(page):
    title, ns, pid = field("title", page), int(field("ns", page)), int(field("id", page))
    r = re.search(r'<redirect title="(.*?)"', page)
    return title, ns, pid, html.unescape(r[1]) if r else None


def body(rev):
    """None when the text of this revision was suppressed."""
    if re.search(r"<text[^>]*deleted=", rev):
        return None
    return field("text", rev)


def wanted(title, ns, redirect, model, text):
    if model not in MODELS or title.endswith("/documentation") or "/testcases" in title:
        return False
    return ns in (10, 828) or (ns == 0 and redirect is None and bool(yoruba_section(text)))


def read_blocks(job):
    """Decompress a run of the dump's independent 100-page blocks; keep what is wanted."""
    path, start, end = job
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read(end - start)
    out = []
    while data:
        d = bz2.BZ2Decompressor()
        for raw in d.decompress(data).split(b"</page>")[:-1]:
            at = raw.index(b"<ns>") + 4
            ns = raw[at : raw.index(b"<", at)]
            if ns not in (b"0", b"10", b"828") or (ns == b"0" and b"Yoruba" not in raw):
                continue
            p = raw.decode()
            title, ns, pid, redirect = head(p)
            rev = REV.search(p)[1]
            model, text = field("model", rev), body(rev) or ""
            if wanted(title, ns, redirect, model, text):
                out.append((title, ns, pid, int(field("id", rev)), field("timestamp", rev), redirect, model, text))
        data = d.unused_data
    return out


def read_daily(path):
    """Every page in one daily file, with its revisions oldest first."""
    out = []
    with bz2.open(path, "rt", encoding="utf-8") as f:
        buf = None
        for line in f:
            if line == "  <page>\n":
                buf = []
            elif line == "  </page>\n":
                p = "".join(buf)
                buf = None
                title, ns, pid, redirect = head(p)
                if ns not in LOOKED_UP | {10, 828}:
                    continue
                revs = []
                for m in REV.finditer(p):
                    r = m[1]
                    text = body(r)
                    if text is not None:
                        who = field("contributor", r)
                        revs.append((int(field("id", r)), field("timestamp", r), field("username", who) or field("ip", who), field("comment", r), field("model", r), text))
                if not revs:
                    continue
                revs.sort()
                # Only a page with Yoruba in it needs more than its last revision.
                sections = [(*r[:4], yoruba_section(r[5]) or "") for r in revs] if ns == 0 else []
                if not any(s[4] for s in sections):
                    sections = [(*r[:4], "") for r in revs[-1:]] if ns == 0 else []
                last = revs[-1]
                out.append((title, ns, pid, last[0], last[1], redirect, last[4], zlib.compress(last[5].encode(), 1), sections))
            elif buf is not None:
                buf.append(line)
    return out


def index(path, dump_size):
    """Offsets of every block, and a sorted table from page title to block."""
    names, at, blocks, seen = array("Q"), array("Q"), [], -1
    with bz2.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            off, _, title = line.rstrip("\n").split(":", 2)
            off = int(off)
            if off != seen:
                blocks.append(off)
                seen = off
            names.append(key(html.unescape(title)))
            at.append(off)
    names, at = np.frombuffer(names, "uint64"), np.frombuffer(at, "uint64")
    order = np.argsort(names)
    return blocks + [dump_size], names[order], at[order]


def in_order(pool, work, jobs, ahead):
    """Results in order, never more than `ahead` waiting in memory. Unlike
    multiprocessing.Pool, this raises if a worker is killed instead of waiting
    for it for ever."""
    jobs, waiting = iter(jobs), collections.deque()
    while True:
        while len(waiting) < ahead and (job := next(jobs, None)) is not None:
            waiting.append(pool.submit(work, job))
        if not waiting:
            return
        yield waiting.popleft().result()


def main():
    d = Path(sys.argv[1])
    src = json.loads((d / "source.json").read_text())
    t0 = time.time()
    say = lambda *a: print(f"[{time.time() - t0:4.0f}s]", *a, flush=True)
    dump = d / f"enwiktionary-{src['dump']}-pages-articles-multistream.xml.bz2"
    idx = d / f"enwiktionary-{src['dump']}-pages-articles-multistream-index.txt.bz2"
    db = d / "pages.db"
    db.unlink(missing_ok=True)

    blocks, names, at = index(idx, dump.stat().st_size)
    np.save(d / "lookup-names.npy", names)
    np.save(d / "lookup-offsets.npy", at)
    say(f"index: {len(names)} pages in {len(blocks) - 1} blocks")
    del names, at

    w = Wtp(db_path=db, lang_code="en", quiet=True)
    sql = w.db_conn
    sql.execute("PRAGMA synchronous=OFF")
    sql.execute("PRAGMA cache_size=-400000")
    sql.executescript("""
        CREATE TABLE source(title PRIMARY KEY, namespace_id, page_id, revision, edited);
        CREATE INDEX source_page ON source(page_id);
        CREATE TABLE newer(title PRIMARY KEY, namespace_id, redirect_to, body);
        CREATE TABLE history(title, revision, edited, editor, comment, section);
    """)

    def put(title, ns, pid, rev, ts, redirect, model, text):
        w.add_page(title, ns, None if redirect else text, redirect_to=redirect, model=model)
        sql.execute("INSERT OR REPLACE INTO source VALUES(?,?,?,?,?)", (title, ns, pid, rev, ts))

    def drop(title):
        sql.execute("DELETE FROM pages WHERE title=?", (title,))
        sql.execute("DELETE FROM source WHERE title=?", (title,))

    workers = os.cpu_count() or 4
    with ProcessPoolExecutor(workers) as pool:
        step = 200
        jobs = ((dump, blocks[i], blocks[min(i + step, len(blocks) - 1)]) for i in range(0, len(blocks) - 1, step))
        for part in in_order(pool, read_blocks, jobs, workers * 2):
            for row in part:
                put(*row)
        sql.commit()
        say(f"dump: kept {sql.execute('SELECT count(*) FROM source').fetchone()[0]} pages")

        begun, edits = set(), 0
        for day in in_order(pool, read_daily, (d / f"daily-{x}.xml.bz2" for x in src["daily"]), min(workers, 3)):
            edits += len(day)
            for title, ns, pid, rev, ts, redirect, model, text, sections in day:
                # Same page, another title: it was moved, and the old title holds
                # either a redirect of its own or nothing.
                for (was,) in sql.execute("SELECT title FROM source WHERE page_id=? AND title<>?", (pid, title)).fetchall():
                    drop(was)
                    sql.execute("INSERT OR IGNORE INTO newer VALUES(?,NULL,NULL,NULL)", (was,))
                before = sql.execute("SELECT revision, edited, body FROM source JOIN pages USING(title, namespace_id) WHERE title=?", (title,)).fetchone()
                if before and before[0] >= rev:
                    continue
                if before and ns == 0 and title not in begun:
                    sql.execute("INSERT INTO history VALUES(?,?,?,'','',?)", (title, before[0], before[1], yoruba_section(before[2] or "") or ""))
                begun.add(title)
                sql.executemany("INSERT INTO history VALUES(?,?,?,?,?,?)", [(title, *s) for s in sections])
                sql.execute("INSERT OR REPLACE INTO newer VALUES(?,?,?,?)", (title, ns, redirect, text))
                plain = zlib.decompress(text).decode()
                if wanted(title, ns, redirect, model, plain):
                    put(title, ns, pid, rev, ts, redirect, model, plain)
                elif before:
                    drop(title)
            sql.commit()
    say(f"daily files: {edits} page edits")

    gone = [t for (t, edited) in sql.execute("SELECT title, edited FROM source").fetchall() if src["deleted"].get(t, "") > edited]
    for t in gone:
        drop(t)
        sql.execute("INSERT OR REPLACE INTO newer VALUES(?,NULL,NULL,NULL)", (t,))
    # Most edited pages never had any Yoruba in them.
    sql.execute("DELETE FROM history WHERE title NOT IN (SELECT title FROM source WHERE namespace_id=0) AND title NOT IN (SELECT title FROM history WHERE section<>'')")
    sql.execute("CREATE INDEX history_title ON history(title, revision)")
    sql.commit()
    init_interwiki_map(w)
    # The four built-in templates ({{!}}, {{=}}, ...) that no dump contains, then
    # which templates have to be expanded before a page is parsed.
    add_default_templates(w)
    w.analyze_templates(analyze_template)
    sql.commit()
    newest, = sql.execute("SELECT max(edited) FROM newer JOIN source USING(title)").fetchone()
    yoruba, = sql.execute("SELECT count(*) FROM source WHERE namespace_id=0").fetchone()
    w.close_db_conn()
    (d / "source.json").write_text(json.dumps({**src, "newestEdit": newest, "yorubaPages": yoruba}, ensure_ascii=False, indent=1))
    say(f"ready: {yoruba} pages with Yoruba, newest edit {newest}; {len(gone)} deleted since the dump: {gone[:20]}")
    # What kaikki.org never told anyone: that the data had stopped moving.
    age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(newest.replace("Z", "+00:00"))
    if age.days > 4:
        raise SystemExit(f"the newest edit in the data is {age.days} days old")


if __name__ == "__main__":
    main()
