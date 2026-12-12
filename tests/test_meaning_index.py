"""The meaning index (scripts/meaning_index.py): passages, sign bits, and
`place` keeping only the blocks of the guide files a drive holds."""

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import meaning_index as mi  # noqa: E402

try:
    import numpy as np
except ImportError:   # numpy comes with the build packages (requirements-build.txt)
    np = None


class CutTest(unittest.TestCase):
    def test_short_page_is_one_passage(self):
        self.assertEqual(mi.cut(["w"] * 40), [(0, ["w"] * 40)])

    def test_overlapping_passages_cover_the_page(self):
        words = [str(i) for i in range(400)]
        parts = mi.cut(words)
        self.assertEqual([s for s, _ in parts], [0, 120, 240, 360])
        self.assertTrue(all(len(w) <= mi.WORDS for _, w in parts))
        self.assertEqual(parts[-1][1][-1], "399")



class FilePagesTest(unittest.TestCase):
    """Passages come from the guide file itself, whole pages (the served page
    shows only the first 3,000 characters), with the machine-read pages."""

    def setUp(self):
        try:
            from pypdf import PdfWriter
        except ImportError:
            self.skipTest("pypdf not installed (requirements-build.txt)")
        import arczim
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.path = "arc/guides/water/scan.pdf"
        pdf = root / self.path
        pdf.parent.mkdir(parents=True)
        w = PdfWriter()
        for _ in range(3):
            w.add_blank_page(200, 200)   # a scan: no text of its own
        with open(pdf, "wb") as f:
            w.write(f)
        self.long = " ".join(f"word{i}" for i in range(900))   # about 7,000 characters
        self.ocr = {self.path: {"sha256": arczim.sha256(pdf), "pages": {1: self.long, 3: "too short"}}}
        self.drive = types.SimpleNamespace(root=root, rows={
            "T9-009": {"id": "T9-009", "title": "Water", "label": "", "format": "pdf", "folder": self.path}},
            guide_path=lambda item_id, part=None: self.path[len("arc/"):])

    def tearDown(self):
        self.tmp.cleanup()

    def test_whole_pages_with_machine_read_text(self):
        self.assertEqual(mi.file_pages(self.drive, "T9-009", self.path, self.ocr), [(1, self.long)])
        _title, ps = mi.file_passages(self.drive, "T9-009", None, self.ocr)
        self.assertEqual(ps[-1]["text"].split()[-1], "word899")
        self.assertEqual({p["page"] for p in ps}, {1})

    def test_machine_text_of_a_changed_file_is_left_out(self):
        self.ocr[self.path]["sha256"] = "0" * 64
        self.assertEqual(mi.file_pages(self.drive, "T9-009", self.path, self.ocr), [])

    def test_kept_passages_are_not_read_again(self):
        cache = Path(self.tmp.name) / "cache"
        cache.mkdir()
        first = mi.cached_passages(self.drive, "T9-009", None, self.path, "a" * 64, self.ocr, cache)
        self.assertEqual(first, mi.file_passages(self.drive, "T9-009", None, self.ocr))
        real = mi.file_passages
        mi.file_passages = lambda *a: self.fail("read again")
        try:
            self.assertEqual(mi.cached_passages(self.drive, "T9-009", None, self.path, "a" * 64,
                                                self.ocr, cache), first)
        finally:
            mi.file_passages = real

    def test_a_new_label_or_machine_text_reads_the_file_again(self):
        key = mi.text_key(self.drive, "T9-009", self.path, "a" * 64, self.ocr)
        self.drive.rows["T9-009"]["label"] = "Clean water"
        self.assertNotEqual(mi.text_key(self.drive, "T9-009", self.path, "a" * 64, self.ocr), key)
        self.drive.rows["T9-009"]["label"] = ""
        self.ocr[self.path]["pages"][2] = "another machine-read page"
        self.assertNotEqual(mi.text_key(self.drive, "T9-009", self.path, "a" * 64, self.ocr), key)


@unittest.skipUnless(np, "numpy not installed (requirements-build.txt)")
class PlaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.drive = self.root / "drive"
        (self.drive / "arc" / "system").mkdir(parents=True)
        # Two guide files on the drive; the pack also holds one the drive lacks,
        # and the drive holds one the pack lacks.
        (self.drive / "arc" / "system" / "CHECKSUMS.sha256").write_text(
            "a" * 64 + "  arc/guides/health/first-aid.pdf\n"
            + "b" * 64 + "  arc/guides/food/canning.pdf\n"
            + "e" * 64 + "  arc/guides/food/newer.pdf\n"
            + "f" * 64 + "  arc/site/knowledge-arc_en_all.zim\n"
            + "0" * 64 + "  arc/software/ai/embedding-model_m.gguf\n", encoding="utf-8")   # the pack's model
        rng = np.random.default_rng(1)
        self.v = mi.to_int8(rng.normal(size=(6, mi.DIMS)))
        blocks = [{"sha256": "a" * 64, "path": "arc/guides/health/first-aid.pdf", "passages": 2},
                  {"sha256": "c" * 64, "path": "arc/guides/home/gone.pdf", "passages": 3},
                  {"sha256": "b" * 64, "path": "arc/guides/food/canning-old-name.pdf", "passages": 1}]
        lines = ([{"path": "arc/guides/health/first-aid.pdf", "page": p, "item": "T9-001", "text": f"aid {p}"} for p in (8, 9)]
                 + [{"path": "arc/guides/home/gone.pdf", "page": p, "item": "T9-003", "text": "gone"} for p in (1, 2, 3)]
                 + [{"path": "arc/guides/food/canning-old-name.pdf", "page": 4, "item": "T9-002", "text": "jars"}])
        info = {"format": mi.FORMAT, "model": "m.gguf", "model_sha256": "0" * 64, "dims": mi.DIMS,
                "words": mi.WORDS, "step": mi.STEP, "made": "2026-12-09", "blocks": blocks}
        self.pack = self.root / "pack.zip"
        mi.write_pack(self.pack, info, self.v, lines)
        self.cat = cat = self.root / "catalog.csv"
        cat.write_text("id,title,label,folder,format\n"
                       "T9-001,First aid,First aid for all,arc/guides/health/first-aid.pdf,pdf\n"
                       "T9-002,Canning,,arc/guides/food/canning.pdf,pdf\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.missing = mi.place(types.SimpleNamespace(pack=self.pack, drive=self.drive, catalog=cat))
        self.out = out.getvalue()
        self.index = self.drive / mi.INDEX

    def tearDown(self):
        self.tmp.cleanup()

    def test_keeps_the_blocks_of_files_on_the_drive_in_order(self):
        kept = np.frombuffer((self.index / "vectors.i8").read_bytes(), np.int8).reshape(-1, mi.DIMS)
        self.assertTrue((kept == np.concatenate([self.v[0:2], self.v[5:6]])).all())
        info = json.loads((self.index / "info.json").read_text(encoding="utf-8"))
        self.assertEqual((info["passages"], info["dims"], info["bits_bytes"]), (3, mi.DIMS, mi.DIMS // 8))

    def test_passages_carry_book_subject_and_the_drives_own_path(self):
        shard = json.loads((self.index / "passages" / "0000.json").read_text(encoding="utf-8"))
        self.assertEqual(shard[0], ["First aid for all", "Health & medicine", "arc/guides/health/first-aid.pdf", 8, "aid 8"])
        self.assertEqual(shard[2][:3], ["Canning", "Food & farming", "arc/guides/food/canning.pdf"])   # found by sha-256

    def test_sign_bits_match_the_numbers(self):
        bits = np.frombuffer((self.index / "bits.bin").read_bytes(), np.uint8).reshape(-1, mi.DIMS // 8)
        self.assertTrue((np.unpackbits(bits, axis=1).astype(bool) == (self.v[[0, 1, 5]] > 0)).all())

    def test_files_with_no_block_are_named(self):
        self.assertEqual(self.missing, ["arc/guides/food/newer.pdf"])
        self.assertIn("NOTE: 1 guide file(s) have no search by meaning", self.out)

    def test_the_page_is_written_beside_the_index(self):
        page = (self.drive / mi.WWW / "index.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("<script"), 2)   # the colour switch and the search, both inline
        self.assertNotIn("src=", page)
        self.assertIn(f"GATE = {mi.GATE}", page)

    def refused(self, **kw):
        """place on a fresh drive with the same CHECKSUMS: the error, and
        whether anything was written."""
        drive = self.root / "fresh"
        (drive / "arc" / "system").mkdir(parents=True, exist_ok=True)
        (drive / "arc" / "system" / "CHECKSUMS.sha256").write_bytes(
            (self.drive / "arc" / "system" / "CHECKSUMS.sha256").read_bytes())
        args = types.SimpleNamespace(pack=kw.pop("pack", self.pack), drive=drive, catalog=self.cat, **kw)
        with self.assertRaises(ValueError) as e, contextlib.redirect_stdout(io.StringIO()):
            mi.place(args)
        self.assertFalse((drive / mi.WWW).exists(), "nothing written")
        return str(e.exception)

    def test_a_pack_made_with_another_model_is_refused(self):
        self.assertIn("another embedding model", self.refused(model_sha="1" * 64))

    def test_the_drives_own_model_is_checked_by_default(self):
        sums = self.root / "fresh-sums"
        lines = (self.drive / "arc" / "system" / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines()
        sums.write_text("\n".join(x for x in lines if "embedding-model" not in x) + "\n", encoding="utf-8")
        drive = self.root / "nomodel"
        (drive / "arc" / "system").mkdir(parents=True, exist_ok=True)
        (drive / "arc" / "system" / "CHECKSUMS.sha256").write_bytes(sums.read_bytes())
        with self.assertRaises(ValueError) as e, contextlib.redirect_stdout(io.StringIO()):
            mi.place(types.SimpleNamespace(pack=self.pack, drive=drive, catalog=self.cat))
        self.assertIn("no embedding model", str(e.exception))

    def test_a_pack_it_cannot_read_is_an_error_in_plain_words(self):
        bad = self.root / "bad.zip"
        bad.write_bytes(b"not a zip")
        self.assertIn("is not a meaning pack this script can read", self.refused(pack=bad))
        import zipfile
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("pack.json", json.dumps({"format": 99, "dims": 8, "model_sha256": "0" * 64}))
        self.assertIn("format 99", self.refused(pack=bad))

    def test_the_command_line_says_why_it_refused(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            mi.main(["place", "--pack", str(self.pack), "--drive", str(self.drive), "--catalog", str(self.cat),
                     "--model-sha", "1" * 64])
        self.assertIn("Search by meaning was not placed", str(e.exception))


if __name__ == "__main__":
    unittest.main()
