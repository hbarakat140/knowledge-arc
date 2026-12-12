"""scripts/update_check.py against a local fake website: broken and changed
files, the Internet Archive's identical copy, a newer Kiwix collection kept
within the pocket limit, the doc sizes, and the build removing an old version.

Run: python -m unittest discover -s tests
"""

import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import assemble  # noqa: E402
import preflight  # noqa: E402
import update_check as uc  # noqa: E402
from test_catalog import FIELDS  # noqa: E402

PDF = b"%PDF-1.7\n" + b"x" * 5000
SHA = hashlib.sha256(PDF).hexdigest()


class Site:
    """Serves self.files {path: (status, body)} with Range support."""

    def __init__(self):
        self.files, self.asked = {}, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.asked.append(self.path)
                status, body = outer.files.get(self.path, (404, b"not here"))
                rng = self.headers.get("Range")
                if status == 200 and rng:
                    a, _, b = rng.split("=", 1)[1].partition("-")
                    start, end = int(a), min(int(b) if b else len(body) - 1, len(body) - 1)
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(body)}")
                    body = body[start:end + 1]
                else:
                    self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def row(**kw):
    r = {k: "" for k in FIELDS}
    r.update(id="T2-900", title="A guide", format="pdf", bundle="pocket", shelf="guides", notes="Checked.")
    r.update(kw)
    return r


class LinksTest(unittest.TestCase):
    def setUp(self):
        self.site = Site()
        self.addCleanup(self.site.close)
        self.ia = Site()   # the Internet Archive, on its own address
        self.addCleanup(self.ia.close)
        self.addCleanup(setattr, uc, "HOST_PAUSE", uc.HOST_PAUSE)
        self.addCleanup(setattr, uc, "WAYBACK", uc.WAYBACK)
        uc.HOST_PAUSE, uc.WAYBACK = 0, self.ia.url

    def check(self, rows, state=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return uc.check_links(rows, state or {})

    def test_a_file_that_answers_is_fine(self):
        self.site.files["/a.pdf"] = (200, PDF)
        r = row(source_url=self.site.url + "/a.pdf", folder="arc/guides/health/a.pdf", size_bytes=str(len(PDF)))
        self.assertEqual(self.check([r]), [])
        self.assertEqual(preflight.probe_url(r["source_url"], "a.pdf"), (None, len(PDF)))

    def test_gone_refused_web_page_and_busy(self):
        self.site.files.update({"/b.pdf": (403, b"no"), "/c.pdf": (200, b"<html>login</html>" * 10),
                                "/d.pdf": (429, b"wait")})
        self.assertEqual(preflight.probe_url(self.site.url + "/a.pdf", "a.pdf")[0], "file not found (HTTP 404)")
        self.assertIn("refuses downloads by script", preflight.probe_url(self.site.url + "/b.pdf", "b.pdf")[0])
        self.assertEqual(preflight.probe_url(self.site.url + "/c.pdf", "c.pdf")[0], "answers with a web page, not the file")
        self.assertIsInstance(preflight.probe_url(self.site.url + "/d.pdf", "d.pdf")[0], preflight.Busy)
        found = self.check([row(id="T2-901", source_url=self.site.url + "/d.pdf", folder="arc/guides/x/d.pdf")])
        self.assertEqual([f.section for f in found], ["busy"])

    def test_a_changed_file_goes_to_a_person(self):
        self.site.files["/a.pdf"] = (200, PDF + b"new edition")
        found = self.check([row(source_url=self.site.url + "/a.pdf", folder="arc/guides/health/a.pdf",
                                size_bytes=str(len(PDF)))])
        self.assertEqual(found[0].section, "person")
        self.assertIn("the publisher changed the file", found[0].text)

    def test_a_broken_link_with_an_identical_capture_is_fixable(self):
        url = self.site.url + "/gone.pdf"
        self.ia.files["/cdx/search/cdx?" + uc.urllib.parse.urlencode(
            {"url": url, "output": "json", "fl": "timestamp,original", "filter": "statuscode:200",
             "collapse": "digest"})] = (200, json.dumps([["timestamp", "original"], ["20200101000000", url],
                                                         ["20250101000000", url]]).encode())
        self.ia.files[f"/web/20250101000000id_/{url}"] = (200, PDF + b"other")   # newest: not identical
        self.ia.files[f"/web/20200101000000id_/{url}"] = (200, PDF)              # identical
        r = row(source_url=url, folder="arc/guides/health/a.pdf", sha256=SHA)
        found = self.check([r])
        self.assertEqual(found[0].section, "fixable")
        raw = f"{self.ia.url}/web/20200101000000id_/{url}"
        self.assertEqual(found[0].fix["url"], raw)
        uc.apply_wayback(found[0].fix["target"], raw, "2027-03-01")
        self.assertEqual(r["source_url"], raw)
        self.assertIn("identical copy (same sha-256)", r["notes"])
        # without a known sha-256 nothing can be proved identical: a person
        found = self.check([row(source_url=url, folder="arc/guides/health/a.pdf")])
        self.assertEqual(found[0].section, "person")
        self.assertIn("no sha-256 known", found[0].text)

    def test_every_file_of_a_list_is_asked_and_fixed_in_its_list(self):
        """Seen 11 Dec 2026: one leaflet of 35 (NEDCC 3.8) went 404."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        self.site.files["/one.pdf"] = (200, PDF)
        (tmp / "T2-950.csv").write_text("file,label,url,updated\n"
                                        f"one_x.pdf,One,{self.site.url}/one.pdf,\n"
                                        f"two_x.pdf,Two,{self.site.url}/two.pdf,\n", encoding="utf-8")
        r = row(id="T2-950", format="pdf (2 files)", folder="arc/guides/reference/leaflets_x",
                source_url="https://example.org/ (2 files)")
        saved = uc.cl.FILE_LISTS
        uc.cl.FILE_LISTS = tmp
        self.addCleanup(setattr, uc.cl, "FILE_LISTS", saved)
        state = {"arc/guides/reference/leaflets_x/two_x.pdf": {"size": len(PDF), "sha256": SHA}}
        items, _ = uc.targets([r], state)
        self.assertEqual([t.name for t in items], ["one_x.pdf", "two_x.pdf"])
        self.assertEqual(items[1].sha, SHA, "the archive's record gives each file's sha-256")
        uc.apply_wayback(items[1], "https://web.archive.org/web/1id_/two.pdf", "2027-03-01", tmp)
        lines = uc.cl.read_csv(tmp / "T2-950.csv")[1]
        self.assertEqual(lines[1]["url"], "https://web.archive.org/web/1id_/two.pdf")
        self.assertEqual(lines[1]["updated"], "2027-03-01")
        self.assertEqual(lines[0]["url"], f"{self.site.url}/one.pdf")

    def test_a_broken_hesperian_chapter_is_never_pointed_at_a_capture(self):
        """Review 12 Dec 2026: the row's address is the book page, not a chapter."""
        chapter = self.site.url + "/en_wtnd_2025_ch05.pdf"
        r = row(id="T1-900", source_url="https://languages.hesperian.org/book", folder="arc/guides/health/en_wtnd")
        saved = uc.targets
        uc.targets = lambda rows, state: ([uc.Target(r, chapter, "en_wtnd_2025_ch05.pdf", sha=SHA)], [])
        self.addCleanup(setattr, uc, "targets", saved)
        found = self.check([r])
        self.assertEqual(found[0].section, "person")
        self.assertEqual(self.ia.asked, [], "no Internet Archive lookup for a chapter")

    def test_no_answer_is_try_again_not_for_a_person(self):
        """Seen 12 Dec 2026: the internet dropped mid-run and 2,029 files went to 'a person'."""
        closed = Site()
        closed.close()   # nothing listens there now: no answer at all
        found = self.check([row(source_url=closed.url + "/a.pdf", folder="arc/guides/health/a.pdf", sha256=SHA)])
        self.assertEqual([f.section for f in found], ["busy"])
        self.assertIsInstance(preflight.probe_url(closed.url + "/a.pdf", "a.pdf")[0], preflight.NoAnswer)
        # a broken link while the Internet Archive does not answer: its copy is unknown, try again
        uc.WAYBACK = closed.url
        self.site.files["/gone.pdf"] = (500, b"error")
        found = self.check([row(source_url=self.site.url + "/gone.pdf", folder="arc/guides/health/a.pdf",
                                sha256=SHA)])
        self.assertEqual([f.section for f in found], ["busy"])
        self.assertIn("Internet Archive did not answer", found[0].text)

    def test_a_file_with_junk_before_its_signature_is_not_the_file(self):
        """download.py checks the first bytes exactly; preflight must agree."""
        self.site.files["/bom.pdf"] = (200, b"\r\n" + PDF)
        self.assertEqual(preflight.probe_url(self.site.url + "/bom.pdf", "bom.pdf")[0],
                         "answers with a web page, not the file")

    def test_every_busy_file_of_an_item_is_reported_up_to_three(self):
        three = [uc.Finding("busy", "T2-191", f"file {i}") for i in range(3)]
        many = [uc.Finding("busy", "T2-192", f"file {i}") for i in range(5)]
        busy = uc.by_section(three + many)["busy"]
        self.assertEqual([f.text for f in busy if f.row_id == "T2-191"], ["file 0", "file 1", "file 2"])
        self.assertEqual(len([f for f in busy if f.row_id == "T2-192"]), 1)
        self.assertIn("5 files", busy[-1].text)


class ApplyTest(unittest.TestCase):
    """--apply writes the catalog as it is at the end of the run, not as it
    was read at the start (review 12 Dec 2026)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.catalog = self.tmp / "catalog.csv"

    def write(self, rows):
        uc.cl.write_csv_atomic(self.catalog, FIELDS, rows)

    def test_edits_made_during_the_run_are_kept(self):
        old = row(source_url="https://example.org/a.pdf", folder="arc/guides/health/a.pdf", sha256=SHA)
        self.write([old])
        start = uc.cl.read_csv(self.catalog)[1]
        t = uc.Target(start[0], old["source_url"], "a.pdf", sha=SHA)
        moved = uc.Target(start[0], "https://example.org/b.pdf", "b.pdf", sha=SHA)
        raw = "https://web.archive.org/web/1id_/https://example.org/a.pdf"
        findings = [uc.Finding("fixable", "T2-900", "a.pdf gone", {"kind": "wayback", "target": t, "url": raw}),
                    uc.Finding("fixable", "T2-900", "b.pdf gone", {"kind": "wayback", "target": moved, "url": raw})]
        self.write([dict(old, notes="Edited meanwhile."), row(id="T2-901", title="Added meanwhile")])
        with contextlib.redirect_stdout(io.StringIO()):
            uc.apply_fixes(findings, "2027-03-01", self.catalog, self.tmp)
        after = {r["id"]: r for r in uc.cl.read_csv(self.catalog)[1]}
        self.assertIn("T2-901", after, "a row added during the run survives")
        self.assertEqual(after["T2-900"]["source_url"], raw)
        self.assertTrue(after["T2-900"]["notes"].startswith("Edited meanwhile."))
        self.assertEqual([f.section for f in findings], ["fixed", "person"],
                         "a fix for an address the row no longer has is left for a person")


class CollectionsTest(unittest.TestCase):
    URL = "https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_maxi_2026-10.zim.meta4"

    def entries(self, *names):
        return [{"meta4": f"https://lb.download.kiwix.org/zim/wikipedia/{n}.meta4", "date": d}
                for n, d in names]

    def test_newer_in_the_feed(self):
        r = row(id="T3-001", format="zim", source_url=self.URL, edition_or_date="2026-10-02",
                folder="arc/collections/wikipedia_en_all_maxi_2026-10.zim")
        newest = uc.newest_in_feed(self.entries(("wikipedia_en_all_maxi_2026-12.zim", "2026-12-05"),
                                                ("wikipedia_en_all_maxi_2026-11.zim", "2026-11-03"),
                                                ("wikipedia_en_all_nopic_2027-01.zim", "2027-01-01")))
        self.assertEqual(uc.collection_update(r, newest), ("wikipedia_en_all_maxi_2026-12.zim", "2026-12-05"))
        self.assertEqual(uc.new_edition_date(r, "wikipedia_en_all_maxi_2026-12.zim", "2026-12-05"), "2026-12-05")
        self.assertEqual(uc.new_edition_date(dict(r, edition_or_date="2026-10"),
                                             "wikipedia_en_all_maxi_2026-12.zim", "2026-12-05"), "2026-12")
        same = uc.newest_in_feed(self.entries(("wikipedia_en_all_maxi_2026-10.zim", "2026-10-02")))
        self.assertIsNone(uc.collection_update(r, same))

    def test_apply_changes_the_row_together_unless_pocket_overflows(self):
        r = row(id="T3-001", format="zim", source_url=self.URL, edition_or_date="2026-10",
                folder="arc/collections/wikipedia_en_all_maxi_2026-10.zim", size_bytes="1000",
                sha256="old", download_date="2026-11-01")
        fix = {"source_url": self.URL.replace("2026-10", "2026-12"),
               "folder": "arc/collections/wikipedia_en_all_maxi_2026-12.zim", "edition_or_date": "2026-12",
               "size_bytes": "2000", "sha256": "new", "old": "wikipedia_en_all_maxi_2026-10.zim",
               "new": "wikipedia_en_all_maxi_2026-12.zim"}
        self.assertIsNone(uc.apply_collection(r, fix, [r], "2027-03-01"))
        self.assertEqual((r["folder"], r["size_bytes"], r["sha256"], r["download_date"]),
                         (fix["folder"], "2000", "new", ""))
        self.assertIn("Updated 2027-03-01 by update_check", r["notes"])
        big = dict(r)
        why = uc.apply_collection(big, dict(fix, size_bytes=str(int(30e9))), [big], "2027-03-01")
        self.assertIn("pocket edition would no longer fit", why)
        self.assertEqual(big["size_bytes"], "2000", "left as it was")
        # pocket already over its limit: a collection outside pocket still updates
        over = row(id="T3-002", format="zim", folder="arc/collections/huge_2026-10.zim", size_bytes=str(int(30e9)))
        full = dict(r, bundle="full", folder="arc/collections/wikipedia_en_all_maxi_2026-10.zim", size_bytes="1000")
        self.assertIsNone(uc.apply_collection(full, fix, [over, full], "2027-03-01"))

    def test_a_meta4_that_is_not_xml_is_busy_not_a_crash(self):
        site = Site()
        self.addCleanup(site.close)
        site.files["/zim/wikipedia_en_all_maxi_2026-12.zim.meta4"] = (200, b"<html>error page")
        r = row(id="T3-001", format="zim", source_url=site.url + "/zim/wikipedia_en_all_maxi_2026-10.zim.meta4",
                folder="arc/collections/wikipedia_en_all_maxi_2026-10.zim")
        with contextlib.redirect_stdout(io.StringIO()):
            found = uc.check_collections([r], self.entries(("wikipedia_en_all_maxi_2026-12.zim", "2026-12-05")))
        self.assertEqual([f.section for f in found], ["busy"])


class ProgramsTest(unittest.TestCase):
    def test_newest_like_keeps_the_platform(self):
        page = ('<a href="kiwix-tools_win-x86_64-3.8.1.zip"> <a href="kiwix-tools_linux-x86_64-3.9.0.tar.gz">'
                '<a href="kiwix-tools_win-x86_64-3.10.0.zip">')
        self.assertEqual(uc.newest_like("kiwix-tools_win-x86_64-3.8.1.zip", page),
                         ("3.10.0", "kiwix-tools_win-x86_64-3.10.0.zip"))
        self.assertGreater(uc.version_key("1.28.5b"), uc.version_key("1.28.5a"))
        self.assertGreater(uc.version_key("153.10.0esr"), uc.version_key("153.9.0esr"))


class SizesTest(unittest.TestCase):
    def test_sizes_more_than_1_gb_off_are_rewritten(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for name in {p[0] for p in uc.make_arc.SIZE_PLACES}:
            (tmp / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, tmp / name)
        rows = uc.cl.read_csv(uc.cl.CATALOG)[1]
        self.assertEqual(uc.rewrite_sizes(rows, tmp), [], "the repo's figures follow make-arc today")
        readme = (tmp / "README.md").read_text(encoding="utf-8")
        full = round(uc.make_arc.edition_sizes(rows)["full"])
        (tmp / "README.md").write_text(readme.replace(f"**Full** | about {full} GB", "**Full** | about 1 GB"),
                                       encoding="utf-8")
        self.assertEqual(uc.rewrite_sizes(rows, tmp), ["README.md"])
        self.assertIn(f"**Full** | about {full} GB", (tmp / "README.md").read_text(encoding="utf-8"))


class SupersededTest(unittest.TestCase):
    def test_only_an_older_version_of_a_held_collection(self):
        held = assemble.collection_books(["arc/collections/wikipedia_en_all_maxi_2026-12.zim",
                                          "arc/guides/health/a.pdf"])
        self.assertTrue(assemble.is_superseded("arc/collections/wikipedia_en_all_maxi_2026-10.zim", held))
        self.assertFalse(assemble.is_superseded("arc/collections/wikipedia_en_all_nopic_2026-10.zim", held))
        self.assertFalse(assemble.is_superseded("arc/pocket/arc/collections/wikipedia_en_all_maxi_2026-10.zim",
                                                held), "the pocket kit's own folder is another collection")
        self.assertFalse(assemble.is_superseded("arc/collections/stray.pdf", held))

    def test_the_old_version_goes_before_the_new_one_is_copied(self):
        """Review 12 Dec 2026: on a nearly full stick both would not fit."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        staging, drive = tmp / "staging", tmp / "drive"
        new = "arc/collections/wikipedia_en_all_maxi_2026-12.zim"
        for root, rel in ((staging, new), (drive, "arc/collections/wikipedia_en_all_maxi_2026-10.zim"),
                          (drive, "arc/collections/other_2026-01.zim")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"zim")
        r = row(id="T3-001", format="zim", folder=new, publisher="kiwix")
        gone = assemble.remove_superseded(drive, staging, [r], [], {"kiwix": {"status": "approved"}})
        self.assertEqual(gone, ["arc/collections/wikipedia_en_all_maxi_2026-10.zim"])
        self.assertTrue((drive / "arc/collections/other_2026-01.zim").is_file())
        self.assertEqual(assemble.remove_superseded(drive, staging, [r], [], {}), [],
                         "a row the gate stops keeps its old version")

    def test_a_copy_drops_the_old_version_the_master_moved_on_from(self):
        import mirror
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        master, copy = tmp / "master", tmp / "copy"
        new, old = "arc/collections/wikipedia_en_all_maxi_2026-12.zim", "arc/collections/wikipedia_en_all_maxi_2026-10.zim"
        for root, rel in ((master, new), (copy, old)):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"zim")
        (master / assemble.CHECKSUMS).parent.mkdir(parents=True, exist_ok=True)
        (master / assemble.CHECKSUMS).write_text(f"{hashlib.sha256(b'zim').hexdigest()}  {new}\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = mirror.main(["--master", str(master), "--copy", str(copy)])
        self.assertEqual(code, 0)
        self.assertFalse((copy / old).exists())
        self.assertTrue((copy / new).is_file())


if __name__ == "__main__":
    unittest.main()
