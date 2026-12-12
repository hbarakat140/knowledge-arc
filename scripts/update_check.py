"""Check every source in the catalog, now and then, while the internet works,
and fix what is safe to fix by itself.

    python scripts/update_check.py
    python scripts/update_check.py --archive "E:/Knowledge Arc archive"
    python scripts/update_check.py --archive "E:/Knowledge Arc archive" --apply

What it checks (it changes nothing without --apply):
  links         every file of every item (each file of a list, each chapter of
                a Hesperian book): does it still answer with the file? Has the
                publisher changed it (another size)?
  collections   a newer version of each Kiwix collection (Wikipedia, MDWiki...)
  programs      a newer version of the drive's programs (Kiwix, Firefox ESR,
                SumatraPDF, MuPDF, llama.cpp)
  new           collections in Kiwix's catalogue that match a topic and are
                not in the catalog yet (scripts/scan_kiwix.py)
  archive       with --archive: old files there that no row uses any more

What --apply fixes, and only this (rule 1: nothing unread gets in):
  - a newer version of a Kiwix collection: same publisher, same collection,
    only fresher (owner, 11 Dec 2026). The row's address, file name, date,
    size and sha-256 change together; skipped if it makes a pocket edition
    over its limit bigger (29 GB on the drive, 27 GB of catalog files), or if
    the row changed during the check (the catalog is read again first).
  - a broken link whose file the Internet Archive kept: only a copy whose
    sha-256 is that of the file we checked (the catalog's, or the archive's
    with --archive), so it is the identical file.
  - the edition sizes stated in the docs (make-arc.py SIZE_PLACES), and
    catalog/candidates-kiwix.csv.
Everything else (a new edition of a document, a link with no identical copy,
a newer program, a new collection) is listed for a person. Then it runs the
catalog tests and stops: it never commits.

Afterwards: look at the changes (git diff), run all the tests, commit; then
make-arc with --archive fetches only what changed and rebuilds the drives
(the build removes the old version of an updated collection).

The report is written to update-report-<date>.md in this folder (not kept in
git). Standard library only.
"""

import argparse
import concurrent.futures
import datetime as dt
import functools
import hashlib
import http.client
import importlib.util
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_lib as cl  # noqa: E402
import download  # noqa: E402
import preflight  # noqa: E402
import scan_kiwix  # noqa: E402

PROBE_TIMEOUT = 30        # seconds per request
HOST_PAUSE = 0.5          # seconds between two requests to one website
HOSTS_AT_ONCE = 16        # websites asked in parallel (each one in turn)
WAYBACK = "https://web.archive.org"
WAYBACK_TRIES = 3         # newest captures downloaded to compare
WAYBACK_MAX_BYTES = 600 * 1024 * 1024
FIREFOX_VERSIONS = "https://product-details.mozilla.org/1.0/firefox_versions.json"
LLAMA_LATEST = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
# Programs whose newest version is read from a page listing their files:
# {address prefix: that page} (None: the file's own folder, Kiwix's listings).
RELEASE_PAGES = {
    "https://download.kiwix.org/release/": None,
    "https://casper.mupdf.com/": "https://mupdf.com/releases",
    "https://files.sumatrapdfreader.org/": "https://www.sumatrapdfreader.org/download-free-pdf-viewer",
}
REPORT_NAME = "update-report-{date}.md"

_spec = importlib.util.spec_from_file_location("make_arc", cl.REPO / "make-arc.py")
make_arc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_arc)


@dataclass
class Finding:
    section: str          # a key of SECTIONS
    row_id: str
    text: str
    fix: dict = field(default_factory=dict)   # what --apply would change


SECTIONS = [   # (key, short name for the summary, heading in the report)
    ("fixed", "Fixed", "Fixed (safe fixes made by --apply)"),
    ("fixable", "Safe to fix", "Safe to fix: run again with --apply"),
    ("person", "For a person", "For a person: read and decide (rule 1)"),
    ("program", "Newer programs", "Newer programs: update by hand, then test on a drive (rule 6)"),
    ("new", "New collections", "New collections in Kiwix's catalogue that match a topic "
                               "(decide: catalog.csv or rejected.csv)"),
    ("archive", "Old files in the archive", "Files in the archive that no row uses any more (safe to delete by hand)"),
    ("busy", "Busy or not checked", "Busy or not checked this time (try again later)"),
]


@functools.lru_cache(maxsize=None)
def page(url):
    """A page fetched once per run (several rows read the same one)."""
    return download.fetch_text(url, PROBE_TIMEOUT)


# ------------------------------------------------------------------- links

@dataclass
class Target:
    row: dict
    url: str
    name: str                  # the file's name (its signature is checked)
    size: int = 0              # expected size, 0 if unknown
    sha: str = ""              # expected sha-256, "" if unknown
    list_file: str = ""        # set for a file of a catalog/files list


def archive_state(archive):
    """{path in the archive: {size, sha256}} from download.py's records (the
    pocket kit keeps its own, with the same paths)."""
    if not archive:
        return {}
    return {**download.State(Path(archive) / cl.KIT).data, **download.State(Path(archive)).data}


def targets(rows, state):
    """Every file to ask about, and findings for items that can't even be
    listed (a Hesperian page with another number of chapters)."""
    out, findings = [], []

    def add(row, url, name, rel, list_file=""):
        entry = state.get(rel, {})
        size = int(row["size_bytes"] or 0) if rel == row["folder"] else 0
        sha = row["sha256"] if rel == row["folder"] else ""
        out.append(Target(row, url, name, size or entry.get("size", 0), sha or entry.get("sha256", ""), list_file))

    for row in rows:
        kind = download.kind_of(row)[0]
        if kind in ("zim", "unsupported") or preflight.hosted(row):
            continue
        if kind in ("pdf", "archive"):
            add(row, row["source_url"], row["folder"], row["folder"])
        elif kind == "file-list":
            for f in cl.file_list(row):
                if not (preflight.hosted_dir(row) / f["file"]).is_file():
                    add(row, f["url"], f["file"], f"{row['folder']}/{f['file']}", f["file"])
        elif kind == "hesperian":
            try:
                urls = download.hesperian_urls(row, PROBE_TIMEOUT)
            except download.Failed as e:
                findings.append(Finding("person", row["id"], f"{row['title']}: {e}"))
                continue
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                findings.append(Finding("busy", row["id"], f"{row['title']}: its page did not answer ({e})"))
                continue
            for url in urls:
                name = url.rsplit("/", 1)[1]
                add(row, url, name, f"{row['folder']}/{name}")
    return out, findings


def probe_all(items):
    """[(target, (problem, size))]: websites in parallel, each website's files
    one after another with a pause (some limit request rates)."""
    by_host = {}
    for t in items:
        by_host.setdefault(preflight.site_of(t.url), []).append(t)

    def run(group):
        out = []
        for i, t in enumerate(group):
            if i:
                time.sleep(HOST_PAUSE)
            out.append((t, preflight.probe_url(t.url, t.name, PROBE_TIMEOUT)))
        return out

    results = []
    with concurrent.futures.ThreadPoolExecutor(HOSTS_AT_ONCE) as pool:
        for out in pool.map(run, by_host.values()):
            bad = sum(1 for _, (problem, _) in out if problem and not isinstance(problem, preflight.Busy))
            print(f"  {preflight.site_of(out[0][0].url)}: {len(out)} file(s)"
                  + (f", {bad} with a problem" if bad else ""), flush=True)
            results += out
    return results


def wayback_captures(url):
    """[(timestamp, original address)] the Internet Archive kept with HTTP 200,
    newest last, one per distinct content."""
    query = urllib.parse.urlencode({"url": url, "output": "json", "fl": "timestamp,original",
                                    "filter": "statuscode:200", "collapse": "digest"})
    rows = json.loads(download.fetch_text(f"{WAYBACK}/cdx/search/cdx?{query}", PROBE_TIMEOUT) or "[]")
    return [(r[0], r[1]) for r in rows[1:]]


def sha256_url(url, limit=WAYBACK_MAX_BYTES):
    h, got = hashlib.sha256(), 0
    with download.open_url(url, timeout=download.TIMEOUT) as r:
        for block in iter(lambda: r.read(download.CHUNK), b""):
            got += len(block)
            if got > limit:
                return None
            h.update(block)
    return h.hexdigest()


def identical_copy(url, sha):
    """(the Internet Archive's raw address of a capture whose sha-256 is sha,
    or None; how many captures it has, None if it did not answer)."""
    if not sha or url.startswith(WAYBACK):
        return None, 0
    try:
        caps = wayback_captures(url)
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        return None, None
    for ts, original in reversed(caps[-WAYBACK_TRIES:]):
        raw = f"{WAYBACK}/web/{ts}id_/{original}"
        try:
            if sha256_url(raw) == sha:
                return raw, len(caps)
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            continue
    return None, len(caps)


def check_links(rows, state):
    print("\n== Links: every file of every item ==")
    items, findings = targets(rows, state)
    print(f"  {len(items)} files on {len({preflight.site_of(t.url) for t in items})} websites", flush=True)
    for t, (problem, size) in probe_all(items):
        label = t.row["title"] + (f": {t.name}" if t.name != t.row["folder"] else "")
        if isinstance(problem, (preflight.Busy, preflight.NoAnswer)):   # the site, or our internet
            findings.append(Finding("busy", t.row["id"], f"{label}: {problem}"))
        elif problem:
            # Only a row's single file or a file-list line can point to a
            # capture: a Hesperian chapter's address comes from the book page.
            raw, n = identical_copy(t.url, t.sha) if t.list_file or t.url == t.row["source_url"] else (None, 0)
            if n is None:
                findings.append(Finding("busy", t.row["id"], f"{label}: {problem} ({t.url}); the Internet "
                                        "Archive did not answer, so its copy could not be checked"))
            elif raw:
                findings.append(Finding("fixable", t.row["id"], f"{label}: {problem}. The Internet Archive kept the "
                                        f"identical file: {raw}", {"kind": "wayback", "target": t, "url": raw}))
            else:
                hint = (f"; the Internet Archive has {n} capture(s), none checked identical" if n else
                        "; no Internet Archive capture" if t.sha else "; no sha-256 known (use --archive)")
                findings.append(Finding("person", t.row["id"], f"{label}: {problem} ({t.url}){hint}. "
                                        "Look up the current address or edition (rule 1)."))
        elif size and t.size and size != t.size and not t.name.endswith(".html"):
            findings.append(Finding("person", t.row["id"], f"{label}: the publisher changed the file "
                                    f"({t.size:,} bytes when checked, {size:,} now; a new edition?): read it, "
                                    "then update the row (rule 1)."))
    return findings


# ------------------------------------------------------------- collections

def zim_name(url):
    """'.../mdwiki_en_all_maxi_2025-11.zim.meta4' -> 'mdwiki_en_all_maxi_2025-11.zim'."""
    return url.rsplit("/", 1)[1].removesuffix(".meta4")


def newest_in_feed(entries):
    """{collection name without date: (newest file name, its date in the file
    name, its date in the feed)}."""
    newest = {}
    for e in entries:
        m = download.ZIM_NAME.match(zim_name(e["meta4"])) if e["meta4"] else None
        if m and (m["book"] not in newest or newest[m["book"]][1] < m["date"]):
            newest[m["book"]] = (m.group(0), m["date"], e["date"])
    return newest


def collection_update(row, newest):
    """(newer file name, its date in the feed) for a ZIM row, or None. The
    feed first; collections it lacks from Kiwix's folder listing."""
    m = download.ZIM_NAME.match(zim_name(row["source_url"]))
    if not m:
        return None
    hit = newest.get(m["book"])
    if hit is None:
        try:
            meta4 = download.newest_same_book(row["source_url"], PROBE_TIMEOUT)
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            return None
        if not meta4:
            return None
        name = zim_name(meta4)
        hit = (name, download.ZIM_NAME.match(name)["date"], "")
    return (hit[0], hit[2]) if hit[1] > m["date"] else None


def new_edition_date(row, name, feed_date):
    """The row's edition_or_date for the new file, in the row's own format."""
    month = download.ZIM_NAME.match(name)["date"][:7]
    return feed_date if len(row["edition_or_date"]) == 10 and feed_date[:7] == month else month


def check_collections(rows, entries):
    print("\n== Kiwix collections: newer versions ==")
    newest = newest_in_feed(entries)
    findings = []
    for row in [r for r in rows if download.kind_of(r)[0] == "zim"]:
        hit = collection_update(row, newest)
        if not hit:
            continue
        name, feed_date = hit
        url = f"{row['source_url'].rsplit('/', 1)[0]}/{name}.meta4"
        try:
            meta = download.parse_meta4(download.fetch_text(url, PROBE_TIMEOUT))
        except (urllib.error.URLError, OSError, ValueError, download.Failed, http.client.HTTPException,
                ET.ParseError, AttributeError) as e:   # ParseError, AttributeError: not a meta4
            findings.append(Finding("busy", row["id"], f"{row['title']}: {name} is out but its meta4 "
                                    f"did not answer ({e})"))
            continue
        old = zim_name(row["source_url"])
        grow = meta["size"] - int(row["size_bytes"] or 0)
        fix = {"kind": "collection", "source_url": url, "folder": f"{row['folder'].rsplit('/', 1)[0]}/{name}",
               "edition_or_date": new_edition_date(row, name, feed_date), "size_bytes": str(meta["size"]),
               "sha256": meta["sha256"] or "", "old": old, "new": name}
        findings.append(Finding("fixable", row["id"], f"{row['title']}: {old} -> {name} "
                                f"({grow / 1e9:+.2f} GB)", fix))
    print(f"  {len(findings)} newer version(s)")
    return findings


# ---------------------------------------------------------------- programs

VERSION = re.compile(r"\d+(?:\.\d+)+[a-z]?")


def version_key(v):
    return tuple((int(n), s) for n, s in re.findall(r"(\d+)([a-z]*)", v))


def newest_like(file_name, text):
    """The newest version in text of a file named like file_name (its version
    number replaced): (version, file name) or None."""
    m = VERSION.search(file_name)
    if not m:
        return None
    pattern = re.escape(file_name[:m.start()]) + r"(\d+(?:\.\d+)+[a-z]?)" + re.escape(file_name[m.end():])
    found = set(re.findall(pattern, text))
    if not found:
        return None
    best = max(found, key=version_key)
    return best, file_name[:m.start()] + best + file_name[m.end():]


def llama_update(row):
    # Tags were build numbers (b12977), now versions (v1.1.1); the row's
    # edition_or_date records both: "b12977 (v1.1.1, 4 Dec 2026)".
    tag = json.loads(page(LLAMA_LATEST))["tag_name"]
    pinned = re.findall(r"\bv(\d+(?:\.\d+)+)|\bb(\d+)\b", row["edition_or_date"] + " " + row["source_url"])
    ver = next((v for v, _ in pinned if v), None)
    build = next((b for _, b in pinned if b), None)
    if tag.startswith("v") and ver:
        return (f"v{ver}", tag) if version_key(tag[1:]) > version_key(ver) else None
    if tag.startswith("b") and build:
        return (f"b{build}", tag) if int(tag[1:]) > int(build) else None
    return f"could not check (latest tag {tag})"


def program_update(row):
    """(current version, newest version) if a newer one is out, None if not,
    or a string saying why it could not be checked."""
    url = row["source_url"]
    name = urllib.parse.unquote(url.rsplit("/", 1)[1])
    try:
        if url.startswith("https://archive.mozilla.org/pub/firefox/releases/"):
            current = re.search(r"/releases/([^/]+)/", url)[1]
            esr = json.loads(page(FIREFOX_VERSIONS))["FIREFOX_ESR"]
            return (current, esr) if version_key(esr) > version_key(current) else None
        if url.startswith("https://github.com/ggml-org/llama.cpp/"):
            return llama_update(row)
        prefix = next((p for p in RELEASE_PAGES if url.startswith(p)), None)
        if prefix is None:
            return None   # pinned on purpose (the models, our meaning pack)
        listing = RELEASE_PAGES[prefix] or url.rsplit("/", 1)[0] + "/"
        current, hit = VERSION.search(name), newest_like(name, page(listing))
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
        return f"could not check ({e})"
    if not hit or not current:
        return "could not check (no version found on the publisher's page)"
    return (current[0], hit[0]) if version_key(hit[0]) > version_key(current[0]) else None


def check_programs(rows):
    print("\n== Programs: newer versions ==")
    findings = []
    for row in [r for r in rows if r["shelf"] == "software"]:
        res = program_update(row)
        if isinstance(res, str):
            findings.append(Finding("busy", row["id"], f"{row['title']}: {res}"))
        elif res:
            extra = (" Search by meaning was measured with this engine: re-check it (docs/ai-helper.md)."
                     if "llama.cpp" in row["source_url"] else "")
            findings.append(Finding("program", row["id"], f"{row['title']}: {res[0]} -> {res[1]}.{extra}"))
    print(f"  {sum(1 for f in findings if f.section == 'program')} newer program(s)")
    return findings


# ----------------------------------------------------------- new + archive

def check_new(feed_bytes):
    """(findings for candidates the committed candidates-kiwix.csv did not
    have yet, the new table)."""
    print("\n== New collections in Kiwix's catalogue ==")
    table = scan_kiwix.candidate_rows(feed_bytes)
    key = lambda r: (r["name"], r["flavour"])  # noqa: E731
    before = {key(r) for r in cl.read_csv(scan_kiwix.OUT)[1]} if scan_kiwix.OUT.is_file() else set()
    new = [r for r in table if r["status"] == "candidate" and key(r) not in before]
    print(f"  {len(new)} new candidate(s)")
    return [Finding("new", "", f"{r['title']} ({r['name']}, {r['size_gb']} GB, topics {r['domains']})")
            for r in new], table


def check_archive(rows, archive):
    """ZIM files in the archive's collection folders that no row names."""
    if not archive:
        return []
    print("\n== The archive: files no row uses ==")
    used = {r["folder"] for r in rows}
    findings = []
    for top in (Path(archive) / cl.ARC / "collections", Path(archive) / cl.KIT / cl.ARC / "collections"):
        for p in sorted(top.glob("*.zim")) if top.is_dir() else []:
            rel = p.relative_to(archive).as_posix()
            if rel not in used and rel.removeprefix(cl.KIT + "/") not in used:
                findings.append(Finding("archive", "", f"{rel} ({p.stat().st_size / 1e9:.1f} GB)"))
    print(f"  {len(findings)} file(s)")
    return findings


# ------------------------------------------------------------------- apply

def note(row, text):
    row["notes"] = (row["notes"].rstrip() + " " + text).strip()


COLLECTION_FIELDS = ("source_url", "folder", "edition_or_date", "size_bytes", "sha256")


def apply_collection(row, fix, rows, today):
    """Change the row to the newer version, unless it makes a pocket edition
    that is over its limit bigger (make-arc.py pocket_fits; a collection not
    in pocket changes nothing there). Returns None, or why it was left."""
    new = dict(row, download_date="", **{k: fix[k] for k in COLLECTION_FIELDS})
    _, drive_before, files_before = make_arc.pocket_fits(rows)
    fits, on_drive, files = make_arc.pocket_fits([new if r is row else r for r in rows])
    if not fits and (on_drive > drive_before or files > files_before):
        return (f"the pocket edition would no longer fit its stick ({on_drive:.1f} GB on the drive, "
                f"{files:.1f} GB of files): decide by hand")
    row.update(new)
    note(row, f"Updated {today} by update_check: {fix['old']} -> {fix['new']} (Kiwix).")
    return None


def apply_wayback(t, raw, today, files_dir=cl.FILE_LISTS, row=None):
    """Point the row (t.row, or row: the same row read again) or its file
    list's line to the identical capture."""
    row = row or t.row
    if t.list_file:
        path = Path(files_dir) / f"{row['id']}.csv"
        fields, lines = cl.read_csv(path)
        for line in lines:
            if line["file"] == t.list_file:
                line["url"], line["updated"] = raw, today
        cl.write_csv_atomic(path, fields, lines)
        note(row, f"{t.list_file}: its address stopped working; from {today} the Internet Archive's "
                    "identical copy (same sha-256).")
    else:
        row["source_url"] = raw
        note(row, f"Address changed {today} by update_check: the publisher's stopped working; the Internet "
                    "Archive's identical copy (same sha-256).")


def apply_fixes(findings, today, catalog=cl.CATALOG, files_dir=cl.FILE_LISTS):
    """Make the 'fixable' findings on the catalog as it is now: read again
    just before writing (CONTRIBUTING: the checks take long, and the catalog
    may have been edited meanwhile). A row that changed meanwhile is left for
    a person. Returns (the rows written, the ids of updated collections)."""
    fields, rows = cl.read_csv(catalog)
    by_id = {r["id"]: r for r in rows}
    updated = set()
    for f in [f for f in findings if f.section == "fixable"]:
        row, fix = by_id.get(f.row_id), f.fix
        if fix["kind"] == "collection":
            same = row is not None and zim_name(row["source_url"]) == fix["old"]
        else:
            t = fix["target"]
            same = row is not None and (t.list_file or row["source_url"] == t.url)
        if not same:
            f.section, f.text = "person", f"{f.text}: the row changed during the check, so it was left as it is"
            continue
        if fix["kind"] == "collection":
            why = apply_collection(row, fix, rows, today)
            if why:
                f.section, f.text = "person", f"{f.text}: {why}"
                continue
            updated.add(row["id"])
        else:
            apply_wayback(fix["target"], fix["url"], today, files_dir, row=row)
        f.section = "fixed"
        print(f"  {f.row_id}: {f.text}")
    cl.write_csv_atomic(catalog, fields, rows)
    return rows, updated


def rewrite_sizes(rows, root=cl.REPO):
    """Rewrite the edition sizes stated in the docs that are more than 1 GB
    off make-arc's estimate (make-arc.py SIZE_PLACES). Returns the files changed."""
    need = make_arc.edition_sizes(rows)
    places = {}
    for name, pattern, editions in make_arc.SIZE_PLACES:
        places.setdefault(name, []).append((pattern, editions))

    def fix(editions):
        def sub(m):
            out, pos = [], m.start()
            for i, edition in enumerate(editions, start=1):
                stated, want = m.group(i), need[edition]
                value = stated if abs(float(stated) - want) <= 1.0 else (
                    f"{want:.1f}" if "." in stated else str(round(want)))
                out.append(m.string[pos:m.start(i)] + value)
                pos = m.end(i)
            return "".join(out) + m.string[pos:m.end()]
        return sub

    changed = []
    for name, pats in places.items():
        path = Path(root) / name
        text = path.read_text(encoding="utf-8")
        new = text
        for pattern, editions in pats:
            new = re.sub(pattern, fix(editions), new, count=1)
        if new != text:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(new)
            changed.append(name)
    return sorted(changed)


def run_tests():
    """The quick tests a catalog change can break: the catalog and the sizes."""
    res = subprocess.run([sys.executable, "-m", "unittest", "test_catalog", "test_make_arc"],
                         cwd=cl.REPO / "tests", capture_output=True, text=True)
    print("\n== Tests (catalog and sizes) ==\n  " + ("OK" if res.returncode == 0 else "FAILED:\n" + res.stderr[-4000:]))
    return res.returncode == 0


# ------------------------------------------------------------------ report

def deeplinks_to_recheck(ids):
    path = cl.REPO / "frontdoor" / "deeplinks.csv"
    if not ids or not path.is_file():
        return []
    return [d for d in cl.read_csv(path)[1] if d["items"] in ids]


def by_section(findings):
    """{section: its findings}; a rate-limited site (the EMA: about 190
    files) shown as one line per item."""
    out = {s: [f for f in findings if f.section == s] for s, *_ in SECTIONS}
    per = {}
    for f in out["busy"]:
        per.setdefault(f.row_id, []).append(f)
    out["busy"] = []
    for rid, fs in per.items():
        out["busy"] += fs if len(fs) <= 3 else [Finding("busy", rid, f"{len(fs)} files: {fs[0].text}, ...")]
    return out


def write_report(path, sections, today, applied, recheck, tests_ok):
    lines = [f"# Update check, {today}", "",
             ", ".join(f"{short}: {len(sections[s])}" for s, short, _ in SECTIONS if sections[s])
             or "Nothing to report: every source answers and nothing newer is out."]
    for s, _, title in SECTIONS:
        if sections[s]:
            lines += ["", f"## {title}", ""]
            lines += [f"- {f.row_id + ': ' if f.row_id else ''}{f.text}" for f in sections[s]]
    if recheck:
        lines += ["", "## Article links to re-check (their collection was updated; the build leaves out any that "
                      "are gone)", ""]
        lines += [f"- {d['topic']} {d['items']} {d['path']} (checked {d['checked'].split(' in ')[0]})" for d in recheck]
    lines += ["", "## Next", ""]
    if applied:
        lines += ["1. Look at the changes (`git diff`), run all the tests (`python -m unittest discover -s tests`), "
                  "commit." + ("" if tests_ok else " **The catalog tests failed: see the screen.**"),
                  "2. Fetch what changed and rebuild: `make-arc --drive <drive> --archive <archive>` (the old "
                  "version of an updated collection is removed from the drive)."]
    else:
        lines += ["Run again with `--apply` for the safe fixes; the rest is for a person."]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


# -------------------------------------------------------------------- main

def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, help="the archive folder: its records give each file's size and "
                    "sha-256 (finds changed files, and identical copies for every file)")
    ap.add_argument("--apply", action="store_true", help="make the safe fixes (see above)")
    ap.add_argument("--skip", nargs="+", default=[], choices=["links", "collections", "programs", "new", "archive"],
                    help="leave out these checks")
    ap.add_argument("--report", type=Path, help="where to write the report")
    args = ap.parse_args(argv)
    today = dt.date.today().isoformat()
    report = args.report or Path.cwd() / REPORT_NAME.format(date=today)

    _, rows = cl.read_csv(cl.CATALOG)
    rows_now = [r for r in rows if r["bundle"] != "decision"]
    state = archive_state(args.archive)
    if args.archive and not state:
        print(f"Note: no download records in {args.archive}; sizes and sha-256 come from the catalog only.")
    findings, feed, table = [], None, None
    if "links" not in args.skip:
        findings += check_links(rows_now, state)
    if not {"collections", "new"} <= set(args.skip):
        try:
            feed = scan_kiwix.fetch(scan_kiwix.FEED)
        except (urllib.error.URLError, OSError) as e:
            findings.append(Finding("busy", "", f"Kiwix's catalogue did not answer ({e}): collections not checked"))
    if feed and "collections" not in args.skip:
        findings += check_collections(rows_now, scan_kiwix.parse_feed(feed))
    if "programs" not in args.skip:
        findings += check_programs(rows_now)
    if feed and "new" not in args.skip:
        new, table = check_new(feed)
        findings += new
    if "archive" not in args.skip:
        findings += check_archive(rows, args.archive)

    updated, tests_ok = set(), True
    if args.apply:
        print("\n== Applying the safe fixes ==")
        rows, updated = apply_fixes(findings, today)
        for name in rewrite_sizes(rows):
            print(f"  edition sizes rewritten in {name}")
        if table:
            cl.write_csv_atomic(scan_kiwix.OUT, list(table[0].keys()), table)
        tests_ok = run_tests()
    sections = by_section(findings)
    write_report(report, sections, today, args.apply, deeplinks_to_recheck(updated), tests_ok)

    print("\n== Summary ==")
    for s, _, title in SECTIONS:
        if sections[s]:
            print(f"  {len(sections[s]):4}  {title}")
    print(f"\nReport: {report}")
    return 0 if tests_ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped. Nothing was changed unless --apply had started writing (the catalog is written "
              "in one step).", flush=True)
        sys.exit(130)
