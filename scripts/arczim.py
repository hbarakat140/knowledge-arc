"""Pack the arc's own collection: the website's pages (full-library version),
the guides' text and a few system files in one ZIM (the main book), with the
guides' text in the search index. kiwix-serve then shows the arc as one
website with one search, and the Kiwix app on Android shows the same subjects.

The guides' PDF files themselves go in part books next to it, one per subject
(pocket items apart from the bigger editions' ones, so a pocket copy takes
only its own parts), each under PART_LIMIT: libzim on Windows cannot write a
ZIM over 2 GiB (see WINDOWS_LIMIT). The main book keeps a small page at each
PDF's own path that forwards to the part holding it, so every link to a PDF
works unchanged, "#page=n" included.

Optional build dependencies (never needed by people using a drive):
    python -m venv .venv-build
    .venv-build/Scripts/python -m pip install -r requirements-build.txt
    .venv-build/Scripts/python scripts/assemble.py ...
Without them assemble.py still builds everything else and says the arc's
collection was skipped.

The file goes in arc/site/ with the other generated pages (not in
arc/collections/, which holds only catalog items), so assemble.py fingerprints
it, mirror.py copies it, and --prune never touches it. Its bytes change on
every build (libzim stamps it), so every mirror copies it again.
"""

import glob
import logging
import os
import shutil
import struct
import zlib
from pathlib import Path

BOOK = "knowledge-arc_en_all"          # the book's name in kiwix-serve addresses
FILE_NAME = f"{BOOK}.zim"
PART_PREFIX = "knowledge-arc_en_guides-"   # the part books: <prefix><subject>[-more][-<n>]
# The most PDF bytes one part holds: under the 2 GiB limit with room for the
# ZIM's own overhead (about 2% on the pocket guides).
PART_LIMIT = 1_800_000_000

MIMETYPES = {".html": "text/html", ".pdf": "application/pdf", ".csv": "text/csv",
             ".txt": "text/plain", ".png": "image/png"}


def available():
    """(True, "") if libzim and pypdf can be imported, else (False, why)."""
    try:
        import libzim.writer  # noqa: F401
        import pypdf  # noqa: F401
    except ImportError as e:
        return False, (f"{e.name or e} is not installed: the arc's own collection (one search over the "
                       "subjects and the guides' text) was skipped. See scripts/arczim.py.")
    return True, ""


def icon_png(size=48, rgb=(26, 95, 180)):
    """A plain square PNG for the library's book list (stdlib only)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    row = b"\x00" + bytes(rgb) * size
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * size)) + chunk(b"IEND", b""))


def pdf_pages(path):
    """The PDF's text, page by page, for the search index ([] if it has none
    or can't be read)."""
    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        return [" ".join((page.extract_text() or "").split()) for page in PdfReader(str(path)).pages]
    except Exception:   # a damaged or scanned PDF still goes in, just without text
        return []


def pdf_text(path):
    """The PDF's text for the search index ('' if it has none or can't be read)."""
    return " ".join(pdf_pages(path))


# A page of a guide is indexed on its own when it holds at least this many
# characters of text (a cover or a blank page is not worth a search result).
PAGE_TEXT_MIN = 80


def guide_pages(src, read=None):
    """A PDF's text page by page, the way the library indexes it: its own text,
    with the scanned pages read by machine (catalog/ocr; read = {"sha256",
    "pages"}) filling the pages that have none. Returns (pages, page numbers
    read by machine, stale); stale: the file no longer matches the
    machine-read text, which is then left out."""
    pages, machine = pdf_pages(src), set()
    if read and sha256(src) != read["sha256"]:
        return pages, machine, True
    for n, text in sorted((read or {}).get("pages", {}).items()):
        pages += [""] * (n - len(pages))
        if len(pages[n - 1]) < PAGE_TEXT_MIN:   # the PDF's own text wins
            pages[n - 1] = text
            machine.add(n)
    return pages, machine, False


def html_text(path):
    """An HTML book's words for the search index (tags, styles and scripts removed)."""
    import html as html_lib
    import re
    raw = Path(path).read_bytes().decode("utf-8", errors="replace")
    raw = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", raw)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", raw)).split())


MACHINE = " (text read by machine)"   # ends the title of a page whose text came from OCR


def sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# libzim's Windows build (4.1.0, 4.0.0 and 3.13.1 alike, tested 3 Dec 2026)
# writes -1 for every position past 2 GiB in a ZIM's header: the file says
# "ready" but no reader can open it, and kiwix-serve leaves it out silently.
WINDOWS_LIMIT = 2 ** 31


def readable(path):
    """Open the ZIM just written and read it through (its own checksum);
    delete it and raise if it is broken, so a bad file never lands on a drive."""
    from libzim.reader import Archive
    try:
        ok = Archive(str(path)).check()
        why = "its checksum does not match"
    except RuntimeError as e:
        ok, why = False, str(e)
    if ok:
        return
    size = Path(path).stat().st_size
    Path(path).unlink(missing_ok=True)
    if os.name == "nt" and size >= WINDOWS_LIMIT:
        why = (f"it is {size / 1e9:.2f} GB and libzim on Windows cannot write a collection over "
               f"{WINDOWS_LIMIT / 1e9:.2f} GB ({why}). For now, build this edition on a Mac or Linux")
    raise RuntimeError(f"the collection just written cannot be read back: {why}")


def plan_parts(files, group_of, limit=None):
    """Which part book holds each PDF: {zim path: book name}.
    files: [(zim path, source file)]; group_of(zim path) -> (subject, pocket).
    A subject's pocket PDFs and its bigger editions' PDFs go in separate parts
    (<subject> and <subject>-more), so the pocket parts are the same on every
    drive; a group over the limit continues in <name>-2, -3... (files in path
    order)."""
    limit = limit or PART_LIMIT
    groups = {}
    for path, src in sorted(files):
        groups.setdefault(group_of(path), []).append((path, Path(src).stat().st_size))
    plan = {}
    for (subject, pocket), members in sorted(groups.items()):
        base = PART_PREFIX + subject + ("" if pocket else "-more")
        n, used = 1, 0
        for path, size in members:
            if size > limit:
                raise RuntimeError(f"{path} is {size / 1e9:.2f} GB, more than one part of the arc's collection "
                                   f"holds ({limit / 1e9:.2f} GB)")
            if used and used + size > limit:
                n, used = n + 1, 0
            used += size
            plan[path] = base + (f"-{n}" if n > 1 else "")
    return plan


def part_title(book):
    """The name people see for a part, e.g. "Knowledge Arc guides: health (PDF files)"."""
    rest = book[len(PART_PREFIX):]
    n = ""
    if rest.rsplit("-", 1)[-1].isdigit():
        rest, n = rest.rsplit("-", 1)
    more = rest.endswith("-more")
    subject = rest[:-len("-more")] if more else rest
    return (f"Knowledge Arc guides: {subject.replace('-', ' and ')}"
            + (", bigger editions" if more else "") + (f", part {n}" if n else "") + " (PDF files)")


def stub_page(title, book, path):
    """Where a PDF's path was in the main book: a page that forwards to the
    PDF in its part book, keeping "#page=n" (inline script; the plain link
    works without it)."""
    import html as html_lib
    from urllib.parse import quote
    target = f"/content/{quote(book)}/{quote(path)}"
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<title>{html_lib.escape(title)} · Knowledge Arc</title>\n'
            f'<script>location.replace("{target}" + location.hash);</script>\n</head>\n<body>\n'
            f'<p><a href="{target}">Open the guide (PDF): {html_lib.escape(title)}</a></p>\n</body>\n</html>\n')


def build_part(out, book, files, date):
    """Write one part book: the PDF files [(zim path, source file, title)] at
    the same paths as in the main book, and a page listing them. No search
    index: the main book carries their text."""
    import html as html_lib
    from urllib.parse import quote
    from libzim.writer import Creator, FileProvider, Hint, Item, StringProvider

    class Entry(Item):
        def __init__(self, path, title, mime, provider, front):
            super().__init__()
            self.path, self.title, self.mime, self.provider, self.front = path, title, mime, provider, front

        def get_path(self):
            return self.path

        def get_title(self):
            return self.title

        def get_mimetype(self):
            return self.mime

        def get_contentprovider(self):
            return self.provider()

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: self.front, Hint.COMPRESS: self.mime != "application/pdf"}

        def get_indexdata(self):
            return None

    title = part_title(book)
    rows = "".join(f'<li><a href="{quote(path)}">{html_lib.escape(t)}</a></li>\n' for path, _, t in sorted(files))
    index = ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
             f'<title>{html_lib.escape(title)}</title>\n</head>\n<body>\n<h1>{html_lib.escape(title)}</h1>\n'
             '<p>The PDF files of the Knowledge Arc\'s guides on this subject. Their pages, search and '
             'descriptions are in the Knowledge Arc collection; these are the files those pages open.</p>\n'
             f'<ul>\n{rows}</ul>\n</body>\n</html>\n')
    out = Path(out)
    tmp = out.with_name(out.name + ".part")
    tmp.unlink(missing_ok=True)
    try:
        with Creator(str(tmp)).config_indexing(False, "eng").config_verbose(False) as c:
            c.set_mainpath("index.html")
            for key, value in {"Name": book, "Title": title, "Description": title[:80], "Language": "eng",
                               "Creator": "Knowledge Arc", "Publisher": "Knowledge Arc", "Date": date,
                               "Tags": "_ftindex:no;_category:other"}.items():
                c.add_metadata(key, value)
            c.add_metadata("Illustration_48x48@1", icon_png(), "image/png")
            c.add_item(Entry("index.html", title, "text/html", lambda: StringProvider(index), True))
            for path, src, file_title in files:
                c.add_item(Entry(path, file_title, MIMETYPES.get(Path(src).suffix.lower(), "application/octet-stream"),
                                 lambda s=str(src): FileProvider(s), False))
        readable(tmp)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
        for left in out.parent.glob(glob.escape(tmp.name) + "_*"):
            shutil.rmtree(left, ignore_errors=True) if left.is_dir() else left.unlink(missing_ok=True)
    return len(files) + 1


def build(out, pages, files, title, description, date, guide_page=None, part_page=None,
          ocr=None, notes=None, elsewhere=None):
    """Write the ZIM to `out`.
    pages: {zim path: (title, html)}; "index.html" is the main page.
    files: [(zim path, source file, title)].
    elsewhere: {zim path: part book} for the files kept in a part book
    (plan_parts): their text, guide page and page parts go in as usual, but
    their own path holds a page forwarding to the part (stub_page).
    guide_page(title, pdf_name, text, machine) -> html: for each PDF, a small page at
    <pdf path>.html that links to it and carries its text in the search index,
    so a search result is a readable page (kiwix shows snippets from the stored
    item, and a PDF's bytes are not readable).
    ocr: {zim path: {"sha256", "pages": {n: text}}}, scanned pages read by
    machine (catalog/ocr): used for pages with no text of their own, if the
    file's sha-256 matches. notes: a list that gets a line for each PDF with
    no searchable text and each file whose machine-read text no longer
    matches. Returns the number of entries."""
    ocr = ocr or {}
    elsewhere = elsewhere or {}
    notes = notes if notes is not None else []
    no_text, changed = [], []
    from libzim.writer import Creator, FileProvider, Hint, IndexData, Item, StringProvider

    class Index(IndexData):
        def __init__(self, title, text):
            self.title, self.text = title, text

        def has_indexdata(self):
            return bool(self.text.strip())

        def get_title(self):
            return self.title

        def get_content(self):
            return self.text

        def get_keywords(self):
            return ""

        def get_wordcount(self):
            return len(self.text.split())

    class Page(Item):
        # No get_indexdata: libzim indexes the HTML itself. (Defining it and
        # returning None would switch indexing off for the page.)
        def __init__(self, path, title, html):
            super().__init__()
            self.path, self.title, self.html = path, title, html

        def get_path(self):
            return self.path

        def get_title(self):
            return self.title

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return StringProvider(self.html)

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: True}

    class PagePart(Page):
        """One page of a guide, indexed with that page's text only (search
        results open the guide at that page). Not a front article: the guide
        page is the one title suggestions show."""
        def __init__(self, path, title, html, text):
            super().__init__(path, title, html)
            self.text = text

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: False}

        def get_indexdata(self):
            return Index(self.title, self.text)

    class GuidePage(Page):
        """Indexed with its PDF's text instead of its own short HTML."""
        def __init__(self, path, title, html, text):
            super().__init__(path, title, html)
            self.text = text

        def get_indexdata(self):
            return Index(self.title, self.text or self.title)

    class Stub(Page):
        """A PDF's own path when the PDF is in a part book: forwards there.
        Not searched (its guide page is) and not a front article."""
        def get_hints(self):
            return {Hint.FRONT_ARTICLE: False}

        def get_indexdata(self):
            return None

    class File(Item):
        def __init__(self, path, src, title):
            super().__init__()
            self.path, self.src, self.title = path, Path(src), title
            self.mime = MIMETYPES.get(self.src.suffix.lower(), "application/octet-stream")
            self.pages, self.machine = [], set()   # machine: page numbers whose text was read by machine
            if self.mime == "application/pdf":
                self.pages, self.machine, stale = guide_pages(self.src, ocr.get(path))
                if stale:
                    changed.append(path)
            if self.mime == "application/pdf" and not any(len(t) >= PAGE_TEXT_MIN for t in self.pages):
                no_text.append(path)
            self.text = " ".join(self.pages)
            self.book = self.mime == "text/html"   # a book saved as one HTML page: searched itself

        def get_path(self):
            return self.path

        def get_title(self):
            return self.title

        def get_mimetype(self):
            return self.mime

        def get_contentprovider(self):
            return FileProvider(str(self.src))

        def get_hints(self):
            if self.book:   # readable text: a search result and a front article
                return {Hint.FRONT_ARTICLE: True, Hint.COMPRESS: True}
            # Already compressed. Not a front article: its guide page is.
            return {Hint.FRONT_ARTICLE: False, Hint.COMPRESS: False}

        def get_indexdata(self):
            if self.book:
                return Index(self.title, html_text(self.src))
            return None   # never index raw PDF bytes; the guide page carries the text

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    if tmp.exists():
        tmp.unlink()
    with Creator(str(tmp)).config_indexing(True, "eng").config_verbose(False) as c:
        c.set_mainpath("index.html")
        for key, value in {"Name": BOOK, "Title": title, "Description": description[:80],
                           "Language": "eng", "Creator": "Knowledge Arc", "Publisher": "Knowledge Arc",
                           "Date": date, "Tags": "_ftindex:yes;_category:other"}.items():
            c.add_metadata(key, value)
        c.add_metadata("Illustration_48x48@1", icon_png(), "image/png")
        for path, (page_title, html) in pages.items():
            c.add_item(Page(path, page_title, html))
        guides = 0
        for path, src, file_title in files:
            item = File(path, src, file_title)
            if path in elsewhere:
                c.add_item(Stub(path, file_title, stub_page(file_title, elsewhere[path], path)))
            else:
                c.add_item(item)
            if guide_page and item.mime == "application/pdf":
                name = path.rsplit("/", 1)[-1]
                parts = [(n, text) for n, text in enumerate(item.pages, 1)
                         if part_page and len(text) >= PAGE_TEXT_MIN]
                # With its pages indexed one by one, the guide's own entry holds
                # only its title and opening, so a search lists the guide once,
                # through its best pages, and its name still finds it.
                index_text = " ".join(item.text.split()[:120]) if parts else item.text
                c.add_item(GuidePage(path + ".html", file_title,
                                     guide_page(file_title, name, item.text, bool(item.machine)), index_text))
                guides += 1
                for n, text in parts:
                    machine = n in item.machine
                    c.add_item(PagePart(f"{path}.p{n}.html", f"{file_title}, page {n}" + (MACHINE if machine else ""),
                                        part_page(file_title, name, n, text, machine), text))
                    guides += 1
    try:
        readable(tmp)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)   # a file that failed its check never stays
        # libzim (on Windows at least) leaves its working index files next to
        # the .part file; they must not land on the drive.
        for left in out.parent.glob(glob.escape(tmp.name) + "_*"):
            shutil.rmtree(left, ignore_errors=True) if left.is_dir() else left.unlink(missing_ok=True)

    def some(paths):
        return ", ".join(sorted(paths)[:12]) + (" ..." if len(paths) > 12 else "")
    if changed:
        notes.append(f"{len(changed)} guide(s) changed since their scanned pages were read by machine, so those "
                     f"pages are not searchable (read them again with scripts/ocr_scans.py): {some(changed)}")
    if no_text:
        notes.append(f"{len(no_text)} guide(s) have no searchable text (scanned, or unreadable): {some(no_text)}")
    return len(pages) + len(files) + guides
