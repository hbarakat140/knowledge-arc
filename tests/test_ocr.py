"""scripts/ocr_scans.py: the parts that need no OCR engine (reading order,
joining lines, the page check). Standard library only."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ocr_scans  # noqa: E402


def box(x0, x1, y, text):
    return (x0, x1, y, y + 10, text, 0.99)


class ReadingOrder(unittest.TestCase):
    def test_two_columns_are_read_one_after_the_other(self):
        # The engine gives lines top to bottom, so the columns come interleaved.
        boxes = [box(50, 950, 0, "TITLE")]
        for i in range(4):
            boxes += [box(50, 450, 20 + 15 * i, f"L{i}"), box(550, 950, 20 + 15 * i, f"R{i}")]
        boxes.append(box(50, 950, 100, "FOOTER"))
        boxes += [box(50, 450, 120, "L5"), box(550, 950, 120, "R5"), box(50, 450, 135, "L6"),
                  box(550, 950, 135, "R6"), box(50, 450, 150, "L7"), box(550, 950, 150, "R7")]
        got = [b[4] for b in ocr_scans.reading_order(boxes, 1000)]
        self.assertEqual(got, ["TITLE", "L0", "L1", "L2", "L3", "R0", "R1", "R2", "R3",
                               "FOOTER", "L5", "L6", "L7", "R5", "R6", "R7"])

    def test_one_column_keeps_the_engines_order(self):
        boxes = [box(50, 950, 15 * i, f"line {i}") for i in range(6)]
        self.assertEqual(ocr_scans.reading_order(boxes, 1000), boxes)

    def test_a_drawing_with_labels_here_and_there_keeps_the_engines_order(self):
        boxes = [box(50, 200, 0, "a"), box(700, 900, 300, "b"), box(100, 300, 600, "c"), box(600, 800, 900, "d")]
        self.assertEqual(ocr_scans.reading_order(boxes, 1000), boxes)


class JoinLines(unittest.TestCase):
    def test_a_word_broken_over_two_lines_is_joined(self):
        self.assertEqual(ocr_scans.join_lines(["the con-", "struction of  a  stove"]),
                         "the construction of a stove")

    def test_a_real_hyphen_stays(self):
        self.assertEqual(ocr_scans.join_lines(["Types of Eco-", "Toilet", "pages 3 -", "five"]),
                         "Types of Eco- Toilet pages 3 - five")


class Verdict(unittest.TestCase):
    TEXT = "Pure clays with no sand or coarse particles are not suitable for the production of stoves."

    def test_a_good_page_is_kept(self):
        self.assertIsNone(ocr_scans.verdict(self.TEXT, 0.97, 0.98, 15))

    def test_a_drawing_or_an_unsure_page_is_left_out(self):
        self.assertIn("too little text", ocr_scans.verdict("CHK 0.25 SCALE", 0.9, 1.0, 2))
        self.assertIn("unsure", ocr_scans.verdict(self.TEXT, 0.70, 0.98, 15))
        self.assertIn("real words", ocr_scans.verdict(self.TEXT, 0.95, 0.40, 15))


if __name__ == "__main__":
    unittest.main()
