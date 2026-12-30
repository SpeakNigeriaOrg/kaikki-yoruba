"""Reading pages: the Yoruba part of one, and any page by title when asked."""
import bz2
import hashlib
import html
import re
import zlib
from pathlib import Path

import numpy as np
from wikitextprocessor import Wtp
from wikitextprocessor.core import Page

HEADING = re.compile(r"^==[ \t]*Yoruba[ \t]*==", re.M)
ANY_LANGUAGE = re.compile(r"^==[^=\n]", re.M)


def yoruba_section(text):
    """All of a page's Yoruba, or None. More than one section means an editor
    pasted a second copy; both are kept, as Wiktionary shows both."""
    found = []
    for m in HEADING.finditer(text):
        after = ANY_LANGUAGE.search(text, m.end())
        found.append(text[m.start() : after.start() if after else len(text)])
    return "".join(s if s.endswith("\n") else s + "\n" for s in found) or None


def key(title):
    return int.from_bytes(hashlib.blake2b(title.encode(), digest_size=8).digest(), "little")


class Lookup:
    """Any page in the dump, newest text first, by reading its block of the dump."""

    def __init__(self, folder, dump, conn):
        self.names = np.load(folder / "lookup-names.npy", mmap_mode="r")
        self.offsets = np.load(folder / "lookup-offsets.npy", mmap_mode="r")
        self.dump = open(folder / f"enwiktionary-{dump}-pages-articles-multistream.xml.bz2", "rb")
        self.conn = conn
        self.found = {}

    def __call__(self, title):
        if title not in self.found:
            self.found[title] = self.read(title)
        return self.found[title]

    def read(self, title):
        for ns, redirect, body in self.conn.execute("SELECT namespace_id, redirect_to, body FROM newer WHERE title=?", (title,)):
            if ns is None:
                return None  # moved away or deleted
            return Page(title, ns, redirect, False, None if redirect else zlib.decompress(body).decode(), "wikitext")
        k = key(title)
        i = int(np.searchsorted(self.names, np.uint64(k)))
        if i >= len(self.names) or int(self.names[i]) != k:
            return None
        self.dump.seek(int(self.offsets[i]))
        d, text = bz2.BZ2Decompressor(), b""
        mark = f"<title>{html.escape(title, quote=False)}</title>".encode()
        while not d.eof:
            text += d.decompress(self.dump.read(1 << 18))
        at = text.find(mark)
        if at < 0:
            return None
        p = text[at : text.index(b"</page>", at)].decode()
        r = re.search(r'<redirect title="(.*?)"', p)
        t = re.search(r"<text[^>]*?>(.*?)</text>", p, re.S)
        ns = int(re.search(r"<ns>(\d+)", p)[1])
        return Page(title, ns, html.unescape(r[1]) if r else None, False, None if r else html.unescape(t[1]) if t else "", "wikitext")


def answer_every_page(lookup):
    """Have wikitextprocessor ask `lookup` for any page the small database lacks."""
    known = Wtp.get_page

    def get_page(self, title, namespace_id=None, no_redirect=False):
        page = known(self, title, namespace_id, no_redirect)
        # Every template and module is in the database already.
        if page is not None or not title or namespace_id in (10, 828):
            return page
        name = title.replace("_", " ").removeprefix("Main:")
        page = lookup(name)
        if page is None or (no_redirect and page.redirect_to) or (namespace_id is not None and page.namespace_id != namespace_id):
            return None
        return page

    get_page.cache_clear = known.cache_clear
    Wtp.get_page = get_page
