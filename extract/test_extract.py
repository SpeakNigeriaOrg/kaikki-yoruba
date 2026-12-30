import datetime as dt
import unittest

from extract import definitions, hold, keep_last, moved, put_tables_back, sense_ids, take_out_tables, translations
from pages import yoruba_section

NOW = dt.datetime(2026, 12, 28, 6, tzinfo=dt.timezone.utc)
FULL = "==Yoruba==\n===Noun===\n# [[house]]\n# [[building]]\n#: {{ux|yo|x}}\n"


class Sections(unittest.TestCase):
    def test_only_the_yoruba_part(self):
        self.assertEqual(yoruba_section("==English==\na\n== Yoruba ==\n===Noun===\nb\n==Zulu==\nc"), "== Yoruba ==\n===Noun===\nb\n")

    def test_a_second_copy_is_kept(self):
        self.assertEqual(yoruba_section("==Yoruba==\na\n==Zulu==\nz\n==Yoruba==\nb"), "==Yoruba==\na\n==Yoruba==\nb\n")

    def test_a_mention_is_not_a_section(self):
        self.assertIsNone(yoruba_section("==English==\nfrom Yoruba"))


class Hold(unittest.TestCase):
    old = (1, "2026-12-01T00:00:00Z", FULL)

    def test_a_fresh_blanking_waits(self):
        history = [self.old, (2, "2026-12-27T10:00:00Z", "")]
        self.assertEqual(hold(None, "2026-12-27T10:00:00Z", history, NOW), (FULL, 1, "2026-12-01T00:00:00Z"))

    def test_one_that_has_stood_is_taken(self):
        history = [self.old, (2, "2026-12-20T10:00:00Z", "")]
        self.assertIsNone(hold(None, "2026-12-20T10:00:00Z", history, NOW))

    def test_an_old_cut_is_not_undone_by_a_fresh_touch(self):
        history = [self.old, (2, "2026-12-10T10:00:00Z", "==Yoruba==\n"), (3, "2026-12-27T10:00:00Z", "==Yoruba==\nx\n")]
        self.assertIsNone(hold("==Yoruba==\nx\n", "2026-12-27T10:00:00Z", history, NOW))

    def test_an_ordinary_edit_is_taken_at_once(self):
        shorter = FULL.replace("# [[building]]\n", "")
        history = [self.old, (2, "2026-12-27T10:00:00Z", shorter)]
        self.assertIsNone(hold(shorter, "2026-12-27T10:00:00Z", history, NOW))

    def test_a_section_moved_to_another_page_is_not_missing(self):
        self.assertTrue(moved(FULL, [definitions("==Yoruba==\n# [[house]]\n# [[building]]\n")]))
        self.assertFalse(moved(FULL, [definitions("==Yoruba==\n# [[tree]]\n")]))


class KeepLast(unittest.TestCase):
    def test_four_weeks_at_most(self):
        page = lambda **k: [{"word": "ilé", "source": {"page": "ile", **k}}]
        self.assertEqual(keep_last(page(), "2026-12-28")[0]["source"]["keptSince"], "2026-12-28")
        self.assertEqual(keep_last(page(keptSince="2026-12-14"), "2026-12-28")[0]["source"]["keptSince"], "2026-12-14")
        self.assertIsNone(keep_last(page(keptSince="2026-11-20"), "2026-12-28"))
        self.assertIsNone(keep_last([], "2026-12-28"))
        self.assertIsNone(keep_last(page(failed=True), "2026-12-28"))


class Tables(unittest.TestCase):
    def test_a_table_leaves_its_neighbours_alone(self):
        text, tables = take_out_tables("* {{dialect synonyms|yo|funfun|id=white}}\n* {{l|yo|àlà}}")
        self.assertNotIn("dialect synonyms", text)
        record = {"senses": [{"synonyms": [{"word": "DIALECTTABLE0"}, {"word": "àlà"}]}]}
        put_tables_back(record, tables)
        self.assertEqual(record["senses"][0], {"synonyms": [{"word": "àlà"}], "dialect_tables": [{"word": "funfun", "id": "white"}]})

    def test_a_table_typed_by_hand_is_read(self):
        row = lambda *cells: "|-\n" + "".join(f'| style="x" | {c}\n' for c in cells)
        page = (
            """{{syn|yo|àrè}}\n<div class="NavFrame" style="width:350px">\n<div class="NavHead" style="x">'''Yoruba varieties (stranger)'''</div>\n<div class="NavContent">\n{| class="wikitable"\n! Family\n"""
            + row("'''Proto-Yoruba'''", "'''Central Yoruba'''", "'''[[Ekiti|Èkìtì]]'''", "{{l-self|yo|ògbèrè}}")
            + row("[[Ifẹ|Ifẹ̀]]", "-")
            + row("Northwest Yoruba", "[[Awori|Àwórì]]", "{{l-self|yo|àjòjì}}, {{l|yo|àjèjì}}")
            + "|}\n</div></div>\n\n====Derived terms===="
        )
        text, tables = take_out_tables(page)
        self.assertEqual(text, "{{syn|yo|àrè}}\n\n* DIALECTTABLE0\n\n\n====Derived terms====")
        got = [(g["family"], g["group"], v["name"], [t["term"] for t in v["terms"]]) for g in tables[0]["typed"]["groups"] for v in g["varieties"]]
        self.assertEqual(got, [("Proto-Yoruba", "Central Yoruba", "Èkìtì", ["ògbèrè"]), ("Proto-Yoruba", "Northwest Yoruba", "Àwórì", ["àjòjì", "àjèjì"])])
        self.assertEqual(tables[0]["typed"]["gloss"], "stranger")

    def test_another_language_is_left(self):
        self.assertEqual(take_out_tables("{{dialect synonyms|zh|x}}"), ("{{dialect synonyms|zh|x}}", []))


class Translations(unittest.TestCase):
    def test_both_ways_of_writing_one(self):
        page = "* {{l|yo|ilé ẹjọ́|t=[[court]]}}\n{{col3|yo|oúnjẹ sísè<t:cooking>|ìjà}}\n#: {{syn|yo|náwó<t:to '''spend''' [[money#Noun|money]]>}}"
        self.assertEqual(translations(page), {"ilé ẹjọ́": "court", "oúnjẹ sísè": "cooking", "náwó": "to spend money"})

    def test_a_word_linked_with_and_without_is_left_out(self):
        self.assertEqual(translations("{{l|yo|ìdá|t=divining}} {{syn|yo|ìdá}}"), {})


class Ids(unittest.TestCase):
    def test_as_kaikki_makes_them(self):
        letter = {"word": "A", "pos": "character", "senses": [{"glosses": []}, {"glosses": []}, {"glosses": [], "senseid": ["yo:white"]}, {"glosses": []}]}
        sense_ids([letter])
        self.assertEqual([s["id"].split("-", 4)[4] for s in letter["senses"]], ["47DEQpj8", "47DEQpj81", "yo:white", "47DEQpj82"])


if __name__ == "__main__":
    unittest.main()
