"""Download what a build reads: Wiktionary's latest complete monthly dump, and
every daily change file since. All of it comes from dumps.wikimedia.org, which
is made for bulk use; nothing here asks the wiki itself for a page.

usage: python fetch.py DIR
"""
import concurrent.futures as cf
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://dumps.wikimedia.org"
AGENT = "kaikki-yoruba extractor (https://github.com/SpeakNigeriaOrg/kaikki-yoruba)"
DUMP = "enwiktionary-{d}-pages-articles-multistream.xml.bz2"
INDEX = "enwiktionary-{d}-pages-articles-multistream-index.txt.bz2"


def get(url, start=0):
    head = {"User-Agent": AGENT, **({"Range": f"bytes={start}-"} if start else {})}
    return urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=60)


def text(url):
    for attempt in range(5):
        try:
            return get(url).read().decode()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except OSError:
            pass
        time.sleep(5 * 2**attempt)
    raise SystemExit(f"could not read {url}")


def save(url, path):
    """Resumes a dropped connection rather than starting a 2 GB file again."""
    part = path.with_suffix(path.suffix + ".part")
    if path.exists():
        return path
    for attempt in range(12):
        have = part.stat().st_size if part.exists() else 0
        try:
            with get(url, have) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                left = int(r.headers["Content-Length"])
                while block := r.read(1 << 20):
                    f.write(block)
                    left -= len(block)
            if left == 0:
                part.rename(path)
                return path
        except OSError as e:
            print(f"  {path.name}: {e}, resuming", flush=True)
        time.sleep(min(60, 5 * 2**attempt))
    raise SystemExit(f"could not download {url}")


def latest_dump():
    """The newest monthly dump whose article files are finished."""
    days = sorted(set(re.findall(r'href="(\d{8})/', text(f"{BASE}/enwiktionary/"))), reverse=True)
    for d in days:
        status = text(f"{BASE}/enwiktionary/{d}/dumpstatus.json")
        jobs = json.loads(status)["jobs"] if status else {}
        # Small wikis list one job; split ones add a "recombine" job for the whole file.
        need = [j for n, j in jobs.items() if n.startswith("articlesmultistreamdump")]
        if need and all(j["status"] == "done" for j in need):
            return d
    raise SystemExit("no finished monthly dump found")


def daily_files(since):
    """Every daily change file from the dump's day on, oldest first.

    The first one overlaps the dump, which is harmless: load.py keeps whichever
    revision is newer. A missing day is not harmless - its edits would be absent
    without anything saying so - so a gap stops the build.
    """
    listing = text(f"{BASE}/other/incr/enwiktionary/")
    days = [d for d in sorted(set(re.findall(r'href="(\d{8})/', listing))) if d >= since]
    done = []
    for d in days:
        state = text(f"{BASE}/other/incr/enwiktionary/{d}/status.txt") or "not started"
        if state.startswith("done"):
            done.append(d)
        elif d != days[-1]:  # the newest may still be being written; an older one may not
            raise SystemExit(f"daily change file for {d} is not finished: {state!r}")
    if not done:
        raise SystemExit(f"no daily change files since {since}")
    first, last = (dt.datetime.strptime(d, "%Y%m%d") for d in (since, done[-1]))
    expected = {(first + dt.timedelta(n)).strftime("%Y%m%d") for n in range((last - first).days + 1)}
    if gap := sorted(expected - set(done)):
        raise SystemExit(f"daily change files missing: {gap}")
    return done


def deletions(since):
    """Pages deleted since the dump, which no change file mentions.

    The one question put to the wiki itself. Without an answer the build goes
    ahead: a deleted word then stays until the next monthly dump.
    """
    out, more = {}, {}
    iso = dt.datetime.strptime(since, "%Y%m%d").strftime("%Y-%m-%dT00:00:00Z")
    try:
        while True:
            q = urllib.parse.urlencode({"action": "query", "list": "logevents", "letype": "delete", "ledir": "newer", "lestart": iso, "lelimit": 500, "leprop": "title|type|timestamp", "format": "json", "formatversion": 2, "maxlag": 5, **more})
            for attempt in range(5):
                try:
                    r = json.load(get(f"https://en.wiktionary.org/w/api.php?{q}"))
                    if "error" not in r:
                        break
                except OSError:
                    pass
                time.sleep(10 * 2**attempt)
            else:
                raise OSError("no answer")
            for e in r["query"]["logevents"]:
                if e.get("action") in ("delete", "restore") and "title" in e:
                    out[e["title"]] = {"action": e["action"], "at": e["timestamp"]}
            if "continue" not in r:
                return {t: v["at"] for t, v in out.items() if v["action"] == "delete"}
            more = r["continue"]
            time.sleep(1)
    except (OSError, KeyError) as e:
        print(f"::warning::Could not read Wiktionary's deletion log ({e}); deleted pages stay until the next dump")
        return {}


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    dump = latest_dump()
    days = daily_files(dump)
    print(f"monthly dump {dump}, daily files {days[0]} to {days[-1]}", flush=True)
    jobs = [(f"{BASE}/enwiktionary/{dump}/{n.format(d=dump)}", out / n.format(d=dump)) for n in (INDEX, DUMP)]
    jobs += [(f"{BASE}/other/incr/enwiktionary/{d}/enwiktionary-{d}-pages-meta-hist-incr.xml.bz2", out / f"daily-{d}.xml.bz2") for d in days]
    # Two at a time: the most the dump servers allow one address.
    with cf.ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda j: save(*j), jobs))
    gone = deletions(dump)
    (out / "source.json").write_text(json.dumps({"dump": dump, "daily": days, "deleted": gone}, ensure_ascii=False, indent=1))
    print(f"ready: {len(days)} daily files, {len(gone)} deletions")


if __name__ == "__main__":
    main()
