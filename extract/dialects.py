"""Write data/dialect-synonyms.json, the source of every Yoruba dialect table,
from the same snapshot of Wiktionary the entries were read from.

usage: python dialects.py DIR OUT.json
"""
import json
import sqlite3
import sys
from pathlib import Path

META = "Module:dialect synonyms/yo"

db = sqlite3.connect(Path(sys.argv[1]) / "pages.db")
rows = {t: (b, r) for t, b, r in db.execute("SELECT title, body, revision FROM pages JOIN source USING(title) WHERE (title = ? OR title GLOB ?) AND redirect_to IS NULL", (META, META + "/?*"))}
body, rev = rows.pop(META)
pages = [{"title": t, "revid": r, "content": b} for t, (b, r) in sorted(rows.items())]
# About 140. Far fewer means the module was moved or renamed on Wiktionary.
if len(pages) < 100 or "export.varieties" not in body:
    raise SystemExit(f"dialect data looks wrong: {len(pages)} pages")
Path(sys.argv[2]).write_text(json.dumps({"source": "en.wiktionary.org", "metadataPage": META, "metadataRevid": rev, "metadataContent": body, "pages": pages}, ensure_ascii=False, indent=2) + "\n")
print(f"{len(pages)} dialect tables")
