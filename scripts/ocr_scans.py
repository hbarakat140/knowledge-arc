"""Read the scanned pages of guides by machine (OCR), check the text, and keep
it in catalog/ocr/<id>.json, so the build can make those pages searchable
with no OCR program (B2, owner 3 Dec 2026: "b", OCR once, check, keep).

A maintainer runs this once when a scanned guide joins the catalog, on files
already downloaded (download.py --dest <staging>). Building an arc never runs
it, and the PDF on the drive stays exactly as published: the text only goes
into the search index, marked "text read by machine".

    python -m venv .venv-ocr
    .venv-ocr/Scripts/python -m pip install -r requirements-ocr.txt
    .venv-ocr/Scripts/python scripts/ocr_scans.py --staging <folder> --ids T2-338 T2-384
        [--review <folder>]   page pictures and their text, for people to compare

Only pages with no text of their own are read (fewer than
arczim.PAGE_TEXT_MIN characters). Each page is checked before it is kept:
  - lines the engine is unsure of (confidence under LINE_MIN) are dropped;
  - a page is kept only if what is left is long enough, the engine's mean
    confidence is at least PAGE_MIN, and at least REAL_MIN of its words are
    real English words (wordfreq), so drawings that give only noise are left
    out, with the reason recorded.
Each file is pinned by its sha-256: if the publisher changes the file, the
build leaves its machine-read pages out and says so, until it is read again.
"""

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arczim  # noqa: E402
import catalog_lib as cl  # noqa: E402

DPI = 200
LINE_MIN = 0.75    # a line read with less confidence is dropped
PAGE_MIN = 0.85    # mean confidence (by characters) a page needs to be kept
REAL_MIN = 0.70    # share of real English words a page needs to be kept
REAL_ZIPF = 1.5    # wordfreq's frequency scale: about once in 30 million words or more
REVIEW_EVERY = 10  # --review: every 10th kept page of each file, plus every borderline one


def row_files(row, staging):
    """[(drive path, file on staging)] for a row's PDFs."""
    if row["folder"].lower().endswith(".pdf"):
        rels = [row["folder"]]
    else:
        rels = [f"{row['folder']}/{f['file']}" for f in cl.file_list(row) if f["file"].endswith(".pdf")]
    return [(rel, Path(staging) / rel) for rel in rels]


def reading_order(boxes, width):
    """The lines of a page in reading order. boxes: [(x0, x1, y0, y1, text,
    score)] in the engine's order (top to bottom). A page in two columns is
    read column by column between the lines that span both (titles)."""
    best = None
    for g in range(int(0.3 * width), int(0.7 * width), max(1, width // 100)):
        left = [b for b in boxes if b[1] <= g]
        right = [b for b in boxes if b[0] >= g]
        span = [b for b in boxes if b[1] > g and b[0] < g]
        if best is None or len(span) < len(best[2]):
            best = (left, right, span)
    left, right, span = best
    side_by_side = sum(1 for a in left if any(a[2] < b[3] and b[2] < a[3] for b in right))
    if len(left) < 3 or len(right) < 3 or side_by_side < 3 or len(span) > 0.25 * len(boxes):
        return boxes   # one column (or a drawing): the engine's order
    out, top = [], float("-inf")
    for s in sorted(span, key=lambda b: b[2]) + [None]:
        bottom = s[2] if s else float("inf")
        for col in (left, right):
            out += sorted((b for b in col if top <= (b[2] + b[3]) / 2 < bottom), key=lambda b: b[2])
        if s:
            out.append(s)
            top = s[2]
    return out


def join_lines(lines):
    """One string; a word broken over two lines ("con-" "struction") is joined."""
    text = ""
    for line in lines:
        line = " ".join(line.split())
        if text.endswith("-") and line[:1].islower() and text[-2:-1].isalpha():
            text = text[:-1] + line
        else:
            text = f"{text} {line}" if text else line
    return text


def real_share(text):
    from wordfreq import zipf_frequency
    words = re.findall(r"[A-Za-z]{2,}", text)
    if not words:
        return 0.0, 0
    return sum(1 for w in words if zipf_frequency(w.lower(), "en") >= REAL_ZIPF) / len(words), len(words)


class Reader:
    def __init__(self):
        from importlib.metadata import version
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
        self.engine = RapidOCR(params={"Rec.lang_type": LangRec.EN, "Rec.ocr_version": OCRVersion.PPOCRV5,
                                       "Rec.model_type": ModelType.MOBILE})
        self.name = (f"RapidOCR {version('rapidocr')} (default detection, PP-OCRv5 English recognition, mobile), "
                     f"onnxruntime {version('onnxruntime')}, pages rendered at {DPI} dpi")

    def page(self, image):
        """(text, confidence, real share, words) for a page image."""
        import numpy as np
        res = self.engine(np.array(image))
        boxes = []
        for box, text, score in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
            if score < LINE_MIN or not text.strip():
                continue
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            boxes.append((min(xs), max(xs), min(ys), max(ys), text, float(score)))
        boxes = reading_order(boxes, image.width)
        text = join_lines(b[4] for b in boxes)
        chars = sum(len(b[4]) for b in boxes)
        conf = sum(b[5] * len(b[4]) for b in boxes) / chars if chars else 0.0
        share, words = real_share(text)
        return text, conf, share, words


def verdict(text, conf, share, words):
    """None if the page is kept, else why it is left out."""
    if len(text) < arczim.PAGE_TEXT_MIN:
        return "too little text (a drawing or a blank page)"
    if conf < PAGE_MIN:
        return f"engine unsure (mean confidence {conf:.2f})"
    if words >= 8 and share < REAL_MIN:
        return f"too few real words ({share:.0%})"
    return None


def read_row(row, staging, reader, review):
    import pypdfium2 as pdfium
    files = {}
    for rel, src in row_files(row, staging):
        if not src.is_file():
            sys.exit(f"{row['id']}: {src} is missing (download it first: download.py --dest {staging})")
        own = arczim.pdf_pages(src)
        doc = pdfium.PdfDocument(str(src))
        todo = [n for n in range(1, len(doc) + 1) if n > len(own) or len(own[n - 1]) < arczim.PAGE_TEXT_MIN]
        if not todo:
            continue
        pages, left_out, scores = {}, {}, {}
        for n in todo:
            image = doc[n - 1].render(scale=DPI / 72).to_pil().convert("RGB")
            text, conf, share, words = reader.page(image)
            why = verdict(text, conf, share, words)
            scores[str(n)] = [round(conf, 3), round(share, 3)]
            if why:
                left_out[str(n)] = why
            else:
                pages[str(n)] = text
            if review is not None:
                kept = sorted(int(k) for k in pages)
                borderline = (not why and (conf < 0.92 or share < 0.85)) or (why and len(text) >= arczim.PAGE_TEXT_MIN)
                if borderline or (not why and kept.index(n) % REVIEW_EVERY == 0):
                    name = f"{row['id']}_{Path(rel).stem}_p{n}"
                    image.save(review / f"{name}.png")
                    (review / f"{name}.txt").write_text(
                        f"{rel} page {n}\nconfidence {conf:.2f}, real words {share:.0%} of {words}\n"
                        f"{'LEFT OUT: ' + why if why else 'KEPT'}\n\n{text}\n", encoding="utf-8")
        print(f"  {rel}: {len(todo)} page(s) without text, {len(pages)} kept, {len(left_out)} left out")
        files[rel] = {"sha256": arczim.sha256(src), "pages": pages, "left_out": left_out, "scores": scores}
    return files


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--staging", required=True, type=Path, help="folder holding the downloaded files (drive layout)")
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--catalog", type=Path, default=cl.CATALOG)
    ap.add_argument("--out", type=Path, default=cl.OCR)
    ap.add_argument("--review", type=Path, help="write page pictures and their text here, for people to compare")
    args = ap.parse_args(argv)
    rows = {r["id"]: r for r in cl.read_csv(args.catalog)[1]}
    unknown = [i for i in args.ids if i not in rows]
    if unknown:
        sys.exit(f"Not in the catalog: {', '.join(unknown)}")
    if args.review:
        args.review.mkdir(parents=True, exist_ok=True)
    reader = Reader()
    args.out.mkdir(parents=True, exist_ok=True)
    for i in args.ids:
        print(f"[{i}] {rows[i]['title']}")
        files = read_row(rows[i], args.staging, reader, args.review)
        target = args.out / f"{i}.json"
        if not files:
            print("  no pages without text: nothing to keep")
            target.unlink(missing_ok=True)
            continue
        data = {"id": i, "read": dt.date.today().isoformat(), "engine": reader.name,
                "check": f"lines under {LINE_MIN} confidence dropped; a page is kept with at least "
                         f"{arczim.PAGE_TEXT_MIN} characters, mean confidence {PAGE_MIN} and "
                         f"{REAL_MIN:.0%} real English words",
                "files": files}
        target.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        kept = sum(len(f["pages"]) for f in files.values())
        print(f"  kept {kept} page(s) in {target.relative_to(cl.REPO) if cl.REPO in target.parents else target}")


if __name__ == "__main__":
    main()
