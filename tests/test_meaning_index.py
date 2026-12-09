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

    def test_page_body_drops_header_and_machine_note(self):
        note = "Text read by machine from a scanned page."
        self.assertEqual(mi.page_body("Book, page 3 (PDF)  " + note + "  Boil  water", note), "Boil water")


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
            + "f" * 64 + "  arc/site/knowledge-arc_en_all.zim\n", encoding="utf-8")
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
        cat = self.root / "catalog.csv"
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


if __name__ == "__main__":
    unittest.main()
