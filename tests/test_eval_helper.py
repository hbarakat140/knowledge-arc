"""Offline tests: the question set (catalog/questions.csv) and the parts of
scripts/eval_helper.py that need no drive. The search itself is measured on a
built drive (`eval_helper.py search`), not here.

    python -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import catalog_lib as cl  # noqa: E402
import eval_helper as ev  # noqa: E402


class QuestionSet(unittest.TestCase):
    """The real question set follows the rules in eval_helper.py's docstring
    and docs/ai-helper.md section 8."""

    @classmethod
    def setUpClass(cls):
        cls.fields, cls.questions = ev.read_questions()
        cls.rows = {r["id"]: r for r in cl.read_csv(cl.CATALOG)[1]}
        cls.topics = {t["id"] for t in cl.read_csv(cl.COVERAGE)[1]}

    def test_schema(self):
        self.assertEqual(self.fields, ev.FIELDS)

    def test_ids_unique_and_named_after_their_topic(self):
        ids = [q["id"] for q in self.questions]
        self.assertEqual(len(ids), len(set(ids)), "duplicate question ids")
        for q in self.questions:
            with self.subTest(q=q["id"]):
                self.assertRegex(q["id"], r"^[A-Z]\d{1,2}-\d{2}$")
                self.assertEqual(q["id"].split("-")[0], q["topic"])
                self.assertIn(q["topic"], self.topics)

    def test_every_question_is_complete(self):
        for q in self.questions:
            with self.subTest(q=q["id"]):
                self.assertIn(q["kind"], ev.KINDS)
                self.assertTrue(q["question"].strip().endswith("?"), "a question ends with ?")
                self.assertTrue(q["words"].strip(), "the words a person would type")
                sources = ev.parse_sources(q["expected_source"])
                if q["kind"] == "not-in-arc":
                    self.assertFalse(sources or q["evidence"].strip(),
                                     "a question the arc can't answer has no source")
                    self.assertTrue(q["notes"].strip(), "say why the arc can't answer it")
                else:
                    self.assertTrue(sources, "an expected source")
                    self.assertTrue(q["evidence"].strip(), "evidence copied from the source")

    def test_sources_are_catalog_items_in_their_own_form(self):
        for q in self.questions:
            for item_id, part, page in ev.parse_sources(q["expected_source"]):
                with self.subTest(q=q["id"], source=item_id):
                    self.assertIn(item_id, self.rows)
                    r = self.rows[item_id]
                    if r["format"].startswith("zim"):
                        self.assertTrue(part, "a collection source names its article")
                        self.assertIsNone(page)
                    elif cl.is_multi_file(r):
                        self.assertTrue(part, "a multi-file item's source names its file")
                    else:
                        self.assertIsNone(part, "a single file has no part")

    def test_the_set_covers_each_kind_and_first_aid(self):
        kinds = {k: sum(q["kind"] == k for q in self.questions) for k in ev.KINDS}
        for k, n in kinds.items():
            self.assertGreater(n, 0, f"no {k} questions")
        self.assertGreaterEqual(sum(q["topic"] == "S1" for q in self.questions), 8, "first aid comes first")


class Parsing(unittest.TestCase):

    def test_sources(self):
        self.assertEqual(ev.parse_sources("T1-003#p8; T2-020/en_wtnd_2025_10.pdf#p8;T2-001/Choking"),
                         [("T1-003", None, 8), ("T2-020", "en_wtnd_2025_10.pdf", 8), ("T2-001", "Choking", None)])
        self.assertEqual(ev.parse_sources(""), [])
        with self.assertRaises(ValueError):
            ev.parse_sources("T1-003 page 8")

    def test_norm_and_text(self):
        self.assertEqual(ev.norm("Don’t  put\nbutter – or grease"), "don't put butter - or grease")
        self.assertEqual(ev.text_of(b"<style>p{}</style><p>Cool &amp; clean</p>").split(), ["Cool", "&", "clean"])


def fake_rows():
    return [
        {"id": "T1-003", "folder": "arc/guides/health/first-aid.pdf", "format": "pdf"},
        {"id": "T2-020", "folder": "arc/guides/health/en_wtnd_2025/", "format": "pdf (32 files)"},
        {"id": "T2-001", "folder": "arc/collections/mdwiki_en_all_maxi_2025-11.zim", "format": "zim"},
    ]


class ResultsAsTheSearchPageListsThem(unittest.TestCase):

    def setUp(self):
        self.drive = ev.Drive("no-such-drive", fake_rows())

    def test_paths_belong_to_their_items(self):
        self.assertEqual(self.drive.owner_of("guides/health/first-aid.pdf"), ("T1-003", None))
        self.assertEqual(self.drive.owner_of("guides/health/en_wtnd_2025/en_wtnd_2025_10.pdf"),
                         ("T2-020", "en_wtnd_2025_10.pdf"))
        self.assertEqual(self.drive.owner_of("site/topics/s1.html"), (None, None))
        self.assertEqual(self.drive.books, {"mdwiki_en_all_maxi_2025-11": "T2-001"})

    def test_each_guide_once_with_every_page_seen(self):
        paths = ["guides/health/first-aid.pdf.p8.html",
                 "site/topics/s1.html",
                 "guides/health/en_wtnd_2025/en_wtnd_2025_10.pdf.p8.html",
                 "guides/health/first-aid.pdf.p10.html",
                 "guides/health/first-aid.pdf.html"]
        self.assertEqual(ev.guides_found(self.drive, paths),
                         [(("T1-003", None), [8, 10]), (("T2-020", "en_wtnd_2025_10.pdf"), [8])])


if __name__ == "__main__":
    unittest.main()
