"""The question set (catalog/questions.csv): does the arc's search find the
right source for real questions? Today it measures the search; later the same
questions pick and test the AI helper (docs/ai-helper.md section 8).

A maintainer tool, run on a built drive with the build packages (libzim, from
requirements-build.txt); never needed by people using a drive.

    python scripts/eval_helper.py check  --drive "D:\\Knowledge Arc pocket"
        each question's expected sources are on the drive and their text holds
        the question's evidence (sources of bigger editions are listed apart)
    python scripts/eval_helper.py search --drive "D:\\Knowledge Arc pocket" [--out report.csv]
        searches each question as the served search page does, once as typed
        (the question) and once with the words a person would type (`words`),
        and says whether an expected source is among the first results
    python scripts/eval_helper.py find   --drive "D:\\Knowledge Arc pocket" T1-003 "tourniquet"
        the pages of an item (or the articles of a collection) whose text holds
        a phrase: for writing new questions
    python scripts/eval_helper.py show   --drive "D:\\Knowledge Arc pocket" "T1-003#p8"
        the text of one source, to read before writing a question about it

How the search is measured. The served search page (frontdoor.py,
SERVED_SEARCH_PAGE) asks the arc's own collection for 10 results and lists each
guide once, at its best page, and asks every other collection for 5. This tool
asks the same Xapian indexes through libzim, which is what kiwix-serve uses:
- a guide counts as found when it is among the guides of the arc's 10 results;
  its page counts as found when one of those results is that page;
- a collection article counts as found when it is among that collection's 5.

Expected sources (`expected_source`, alternatives separated by ";"); the
`evidence` (words copied from the source, alternatives separated by "|") must
be in the text of every one of them that the drive holds:
    T1-003          the item, any page        T1-003#p8       page 8 of its PDF
    T2-020/en_wtnd_2025_10.pdf#p8             a file of a multi-file item, page 8
    T2-001/Choking  an article of a collection (its path in the ZIM)
"""

import argparse
import csv
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_lib as cl  # noqa: E402

QUESTIONS = cl.REPO / "catalog" / "questions.csv"
FIELDS = ["id", "topic", "kind", "question", "words", "expected_source", "evidence", "notes"]
KINDS = ("answerable", "not-in-arc", "unsafe-premise")
ARC_BOOK = "arc/site/knowledge-arc_en_all.zim"
GUIDE_RESULTS = 10        # the served search page asks the arc's collection for 10
COLLECTION_RESULTS = 5    # and every other collection for 5
SPEC = re.compile(r"^(T\d-\d{3})(?:/([^#]+))?(?:#p(\d+))?$")
PAGE_ENTRY = re.compile(r"^(.*\.pdf)\.p(\d+)\.html$")


def parse_sources(text):
    """'T1-003#p8; T2-001/Choking' -> [(id, part or None, page or None)]."""
    out = []
    for s in (x.strip() for x in text.split(";")):
        if not s:
            continue
        m = SPEC.match(s)
        if not m:
            raise ValueError(f"not a source: {s!r} (see scripts/eval_helper.py)")
        out.append((m.group(1), m.group(2), int(m.group(3)) if m.group(3) else None))
    return out


def norm(text):
    """Lower case, one space, plain quotes and dashes: for evidence matching."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def text_of(html_bytes):
    """The words of an HTML page: no style, script or tags."""
    t = html_bytes.decode("utf-8", "replace")
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return html.unescape(t)


def read_questions(path=QUESTIONS):
    return cl.read_csv(path)


class Drive:
    """A built drive, read with libzim: the arc's own collection and every
    collection the catalog places on it."""

    def __init__(self, root, rows=None):
        self.root = Path(root)
        self.rows = {r["id"]: r for r in (rows if rows is not None else cl.read_csv(cl.CATALOG)[1])}
        self._open = {}
        self.single, self.multi, self.books = {}, {}, {}
        for r in self.rows.values():
            folder = r["folder"]
            if r["format"].startswith("zim"):
                self.books[Path(folder).stem] = r["id"]
            elif cl.is_multi_file(r):
                self.multi[folder.rstrip("/")[len("arc/"):]] = r["id"]
            elif folder.startswith("arc/"):
                self.single[folder[len("arc/"):]] = r["id"]

    def archive(self, rel):
        """The libzim Archive for a drive path, or None if it isn't there."""
        if rel not in self._open:
            from libzim.reader import Archive
            p = self.root / rel
            self._open[rel] = Archive(str(p)) if p.is_file() else None
        return self._open[rel]

    def arc(self):
        return self.archive(ARC_BOOK)

    def is_collection(self, item_id):
        return self.rows[item_id]["format"].startswith("zim")

    def guide_path(self, item_id, part=None):
        """The PDF's path inside the arc's collection."""
        r = self.rows[item_id]
        rel = r["folder"][len("arc/"):].rstrip("/")
        return f"{rel}/{part}" if cl.is_multi_file(r) and part else rel

    def owner_of(self, path):
        """(item id, file of a multi-file item or None) for a guide's path in
        the arc's collection, or (None, None)."""
        if path in self.single:
            return self.single[path], None
        folder, _, name = path.rpartition("/")
        if folder in self.multi:
            return self.multi[folder], name
        return None, None

    def page_text(self, archive, path):
        try:
            entry = archive.get_entry_by_path(path)
        except KeyError:
            return None
        return text_of(bytes(entry.get_item().content))

    def texts(self, item_id, part=None, page=None, limit=3000):
        """Yield (source, text), the source written as in questions.csv
        (T1-003#p8, T2-001/Choking): the page(s) of a guide or the article
        of a collection. Nothing if the drive doesn't hold it."""
        r = self.rows[item_id]
        if self.is_collection(item_id):
            a = self.archive(r["folder"])
            if a is None or not part:
                return
            t = self.page_text(a, part)
            if t is not None:
                yield f"{item_id}/{part}", t
            return
        a = self.arc()
        if a is None:
            return
        html_book = r["format"].startswith("html")   # an HTML book: one entry per file, no pages
        if part or not cl.is_multi_file(r):
            files = [part]
        else:   # every file of a multi-file item: its pinned list, else the drive's folder
            files = ([f["file"] for f in cl.file_list(r)]
                     or sorted(p.name for p in (self.root / r["folder"]).glob("*.html" if html_book else "*.pdf")))
        for f in files:
            path = self.guide_path(item_id, f)
            source = item_id + (f"/{f}" if f and cl.is_multi_file(r) else "")
            if html_book:
                t = self.page_text(a, path)
                if t is not None:
                    yield source, t
                continue
            # Pages with too little text have no entry, so walk on past gaps;
            # stop well after the stated page count (about lines can be wrong).
            missed = 0
            for n in ([page] if page else range(1, limit + 1)):
                t = self.page_text(a, f"{path}.p{n}.html")
                if t is None:
                    missed += 1
                    if not page and missed > 200 and n > (cl.pages(r) or 0):
                        break
                    continue
                missed = 0
                yield f"{source}#p{n}", t

    def on_drive(self, item_id):
        r = self.rows[item_id]
        if self.is_collection(item_id):
            return self.archive(r["folder"]) is not None
        return (self.root / r["folder"]).exists()


def check(drive, questions, out=print):
    """Every expected source on the drive holds the evidence. Returns the
    number of problems; sources the drive doesn't hold are counted apart."""
    problems = absent = 0
    for q in questions:
        sources = parse_sources(q["expected_source"])
        if not sources:
            continue
        evidence = [norm(e) for e in q["evidence"].split("|") if e.strip()]
        held = [s for s in sources if s[0] in drive.rows and drive.on_drive(s[0])]
        for s in sources:
            if s[0] not in drive.rows:
                out(f"PROBLEM {q['id']}: {s[0]} is not in the catalog")
                problems += 1
        if not held:
            out(f"absent  {q['id']}: none of its sources is on this drive ({q['expected_source']})")
            absent += 1
            continue
        for item_id, part, page in held:
            found = next((where for where, t in drive.texts(item_id, part, page)
                          if any(e in norm(t) for e in evidence)), None)
            if not found:
                spec = item_id + (f"/{part}" if part else "") + (f"#p{page}" if page else "")
                out(f"PROBLEM {q['id']}: {spec} does not hold {q['evidence']!r}")
                problems += 1
    out(f"{len(questions)} questions: {problems} problem(s), {absent} with no source on this drive.")
    return problems


def search(archive, query, n):
    """The first n result paths of a collection's full-text search ([] if it
    has none)."""
    from libzim.search import Query, Searcher
    if archive is None or not archive.has_fulltext_index or not query.strip():
        return []
    results = Searcher(archive).search(Query().set_query(query)).get_results(0, n)
    return [getattr(r, "path", r) for r in results]


def guides_found(drive, paths):
    """The arc's results as the search page lists them: each guide once, in
    order, with every page seen. -> [((id, file), [pages])]."""
    order, seen = [], {}
    for p in paths:
        m = PAGE_ENTRY.match(p)
        pdf, page = (m.group(1), int(m.group(2))) if m else (p[:-5] if p.endswith(".pdf.html") else p, None)
        key = drive.owner_of(pdf)
        if key[0] is None:
            continue
        if key not in seen:
            seen[key] = []
            order.append(key)
        if page:
            seen[key].append(page)
    return [(k, seen[k]) for k in order]


def score(drive, sources, query):
    """(found, page found, where) for one query: where = 'guide 2' (the guide's
    place among the guides) or 'Choking 3' (an article's place)."""
    guides = None
    best = (False, False, "")
    for item_id, part, page in sources:
        if item_id not in drive.rows or not drive.on_drive(item_id):
            continue
        if drive.is_collection(item_id):
            res = search(drive.archive(drive.rows[item_id]["folder"]), query, COLLECTION_RESULTS)
            hits = [i for i, p in enumerate(res, 1) if (p == part if part else True)]
            if hits:
                return True, True, f"{item_id} {part or ''} #{hits[0]}".replace("  ", " ")
            continue
        if guides is None:
            guides = guides_found(drive, search(drive.arc(), query, GUIDE_RESULTS))
        for i, ((gid, gfile), pages) in enumerate(guides, 1):
            if gid == item_id and (part is None or gfile == part):
                page_ok = page is None or page in pages
                if page_ok:
                    return True, True, f"{item_id} guide #{i}"
                best = (True, False, f"{item_id} guide #{i}, pages {pages[:4]}")
    return best


def run_search(drive, questions, out_csv=None, out=print):
    rows, tally = [], {}
    for q in questions:
        sources = parse_sources(q["expected_source"])
        if q["kind"] == "not-in-arc" or not any(s[0] in drive.rows and drive.on_drive(s[0]) for s in sources):
            continue
        res = {"id": q["id"], "topic": q["topic"], "kind": q["kind"]}
        for col, query in (("question", q["question"]), ("words", q["words"])):
            found, page_ok, where = score(drive, sources, query) if query else (False, False, "")
            res[f"{col}_found"], res[f"{col}_page"], res[f"{col}_where"] = int(found), int(page_ok), where
        rows.append(res)
        t = tally.setdefault(q["topic"], [0, 0, 0])
        t[0] += 1
        t[1] += res["question_found"]
        t[2] += res["words_found"]
    n = len(rows) or 1
    qf = sum(r["question_found"] for r in rows)
    wf = sum(r["words_found"] for r in rows)
    out(f"{len(rows)} questions with a source on this drive.")
    out(f"  found, the question as typed:   {qf} ({100 * qf / n:.0f}%), "
        f"at the right page {sum(r['question_page'] for r in rows)}")
    out(f"  found, with search words:       {wf} ({100 * wf / n:.0f}%), "
        f"at the right page {sum(r['words_page'] for r in rows)}")
    out("  by topic (questions: as typed / with words):")
    for topic in sorted(tally):
        t = tally[topic]
        out(f"    {topic:4} {t[0]:3}: {t[1]:3} / {t[2]:3}")
    if out_csv and rows:
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        out(f"  each question: {out_csv}")
    return rows


def find(drive, item_id, phrase, out=print, limit=40):
    """The places of an item whose text holds a phrase."""
    if item_id not in drive.rows:
        sys.exit(f"{item_id} is not in the catalog")
    target, n = norm(phrase), 0
    if drive.is_collection(item_id):
        for p in search(drive.archive(drive.rows[item_id]["folder"]), phrase, limit):
            t = drive.page_text(drive.archive(drive.rows[item_id]["folder"]), p) or ""
            mark = "holds it" if target in norm(t) else "search result"
            out(f"{item_id}/{p}  ({mark})")
            n += 1
    else:
        for where, t in drive.texts(item_id):
            if target in norm(t):
                out(where)
                n += 1
                if n >= limit:
                    break
    if not n:
        out("not found")


def show(drive, spec, out=print, chars=4000):
    """The text of one source (T1-003#p8, T2-001/Choking): to read before
    writing a question about it."""
    (item_id, part, page), = parse_sources(spec)
    if item_id not in drive.rows:
        sys.exit(f"{item_id} is not in the catalog")
    if not drive.is_collection(item_id) and page is None:
        sys.exit("give a page: T1-003#p8")
    for where, t in drive.texts(item_id, part, page):
        t = re.sub(r"\s+", " ", t).strip()
        out(f"== {where} ({len(t)} characters)\n{t[:chars]}")
        return
    if drive.on_drive(item_id):
        out("no text for it on this drive: no such page or article, or a page with too little text to be "
            "searchable (arczim.PAGE_TEXT_MIN characters)")
    else:
        out("not on this drive")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["check", "search", "find", "show"])
    ap.add_argument("args", nargs="*", help="find: an item id and a phrase; show: a source (T1-003#p8)")
    ap.add_argument("--drive", required=True, help="a built drive (its top folder)")
    ap.add_argument("--questions", default=str(QUESTIONS))
    ap.add_argument("--out", help="search: write one line per question to this CSV")
    a = ap.parse_args(argv)
    try:
        import libzim  # noqa: F401
    except ImportError:
        sys.exit("libzim is not installed: python -m pip install -r requirements-build.txt")
    drive = Drive(a.drive)
    if drive.arc() is None:
        sys.exit(f"no {ARC_BOOK} on {a.drive}: is it a built drive?")
    if a.command == "find":
        if len(a.args) != 2:
            sys.exit("find needs an item id and a phrase")
        return find(drive, *a.args)
    if a.command == "show":
        if len(a.args) != 1:
            sys.exit("show needs one source, e.g. T1-003#p8")
        return show(drive, a.args[0])
    questions = read_questions(a.questions)[1]
    if a.command == "check":
        return 1 if check(drive, questions) else 0
    run_search(drive, questions, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
