"""Offline end-to-end tests for assemble.py and mirror.py, using small fake
PDFs in temporary folders. No network.

    python -m unittest discover -s tests
"""

import contextlib
import csv
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import arczim  # noqa: E402
import catalog_lib as cl  # noqa: E402
import assemble  # noqa: E402
import frontdoor  # noqa: E402
import mirror  # noqa: E402
from test_catalog import FIELDS, row  # noqa: E402

try:
    import numpy as np
except ImportError:   # numpy comes with the build packages (requirements-build.txt)
    np = None

A = "arc/guides/home/a_signed_2026.pdf"
B = "arc/guides/home/b_pending_2026.pdf"
HTML = "2 If nothing opens.html"
TXT = "arc/START-HERE.txt"
BAT = "1 Open Knowledge Arc (Windows).bat"
COMMAND = "1 Open Knowledge Arc (Mac).command"
PS1 = "arc/system/open-knowledge-arc.ps1"
SH = "arc/open-knowledge-arc.sh"
SEARCH = "arc/site/search.html"


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = fn(*args)
    return code, out.getvalue()


class Fixture(unittest.TestCase):
    """A staging folder with two fake PDFs (one signed, one pending), a
    catalog, publishers and a small front-door folder."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.staging, self.drive, self.copy = root / "staging", root / "drive", root / "copy"
        state = {}
        for rel, body in ((A, b"%PDF-1.4 signed item\n" * 50), (B, b"%PDF-1.4 pending item\n" * 50)):
            p = self.staging / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body)
            st = p.stat()
            state[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns,
                          "sha256": hashlib.sha256(body).hexdigest()}
        (self.staging / ".download-state.json").write_text(json.dumps(state), encoding="utf-8")
        self.sha = {rel: e["sha256"] for rel, e in state.items()}

        self.catalog = root / "catalog.csv"
        self.publishers = root / "publishers.csv"
        tags = dict(topic="S2", shelf="guides", audience="all", job="primary")
        rows = [row(id="T2-001", title="Signed", publisher="ok", folder=A, format="pdf",
                    tier="2", bundle="core", reviewer="owner 2026-11-18", paper="first",
                    about="Boiling and filtering. 12 pages.", **tags),
                row(id="T2-002", title="Pending", publisher="pend", folder=B, format="pdf",
                    tier="2", bundle="core", reviewer="pending-owner", paper="more",
                    about="Bleach doses. 3 pages.", **tags)]
        with open(self.catalog, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        with open(self.publishers, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "status"], lineterminator="\n")
            w.writeheader()
            w.writerows([{"id": "ok", "status": "approved"}, {"id": "pend", "status": "approved-pending-owner"}])

        # A small front-door folder: one situation pointing at the signed item.
        self.fd = root / "frontdoor"
        (self.fd / "drafts").mkdir(parents=True)
        (self.fd / "notes").mkdir(parents=True)
        (self.fd / "situations.csv").write_text(
            "order,situation,topic,item_id,pdf_page,label,checked\n"
            "06,Water may be unsafe to drink,S2,T2-001,3,Signed guide,test\n"
            "06,Water may be unsafe to drink,S2,T2-002,2,Pending guide,test\n", encoding="utf-8")
        (self.fd / "numbers.csv").write_text("number,what,source,checked\n112,All emergencies,x,test\n",
                                             encoding="utf-8")
        (self.fd / "drafts" / "06_water-metric.txt").write_text("DRAFT-MARKER bleach dose", encoding="utf-8")
        (self.fd / "notes" / "06_water-boil.txt").write_text("NOTE-MARKER boil 1 minute", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def assemble(self, *extra):
        return quiet(assemble.main, ["--staging", str(self.staging), "--drive", str(self.drive),
                                     "--bundle", "core", "--catalog", str(self.catalog),
                                     "--publishers", str(self.publishers),
                                     "--frontdoor", str(self.fd), *extra])

    def checksums(self, drive):
        text = (drive / assemble.CHECKSUMS).read_text(encoding="utf-8")
        return {line[66:]: line[:64] for line in text.splitlines()}


class BuildTest(Fixture):
    def set_status(self, pub, status):
        with open(self.publishers, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "status"], lineterminator="\n")
            w.writeheader()
            w.writerows([{"id": "ok", "status": "approved"}, {"id": pub, "status": status}])

    def test_every_catalog_item_goes_on_signed_or_not(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertTrue((self.drive / A).exists())
        self.assertTrue((self.drive / B).exists(), "an unsigned row of a vetted publisher goes on")
        self.assertEqual(self.checksums(self.drive)[A], self.sha[A])
        self.assertNotIn("TEST BUILD", (self.drive / "arc/system/VERSION.txt").read_text())

    def test_a_newer_kiwix_version_is_noted_in_the_version_log(self):
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state[A]["source"] = "a_signed_2027.pdf"   # what download.py records for a replaced version
        state_path.write_text(json.dumps(state), encoding="utf-8")
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertIn(f"Newer than the catalog: {A} holds a_signed_2027.pdf",
                      (self.drive / "arc/system/VERSION.txt").read_text(encoding="utf-8"))

    def test_candidate_publishers_stay_off(self):
        self.set_status("pend", "candidate")
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertFalse((self.drive / B).exists())
        self.assertIn("T2-002: publisher status is candidate", out)

    def test_one_drive_build_in_place(self):
        """Downloaded straight onto the drive: staging is the drive."""
        code, out = quiet(assemble.main, ["--staging", str(self.staging), "--drive", str(self.staging),
                                          "--bundle", "core", "--catalog", str(self.catalog),
                                          "--publishers", str(self.publishers), "--frontdoor", str(self.fd)])
        self.assertEqual(code, 0, out)
        self.assertIn("kept", out)
        sums = self.checksums(self.staging)
        self.assertEqual(sums[A], self.sha[A])
        self.assertNotIn(".download-state.json", sums)
        # A damaged file is reported, never deleted (it is the only copy).
        target = self.staging / A
        st = target.stat()
        data = bytearray(target.read_bytes())
        data[5] ^= 0xFF
        target.write_bytes(data)
        os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
        code, out = quiet(assemble.main, ["--staging", str(self.staging), "--drive", str(self.staging),
                                          "--bundle", "core", "--catalog", str(self.catalog),
                                          "--publishers", str(self.publishers), "--frontdoor", str(self.fd)])
        self.assertEqual(code, 1)
        self.assertIn("changed since it was downloaded", out)
        self.assertTrue(target.exists())

    def test_bit_rot_with_unchanged_date_is_caught_and_repaired(self):
        self.assemble()
        target = self.drive / A
        st = target.stat()
        data = bytearray(target.read_bytes())
        data[100] ^= 0xFF
        target.write_bytes(data)
        os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))  # rot keeps the date

        code, out = self.assemble()
        self.assertEqual(code, 1, "a repaired file must be reported")
        self.assertIn("repaired", out)
        self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), self.sha[A])
        self.assertEqual(self.checksums(self.drive)[A], self.sha[A])

    def test_leftovers_of_a_dropped_item_are_not_fingerprinted_or_mirrored(self):
        code, out = self.assemble("--allow-pending")
        self.assertTrue((self.drive / B).exists())
        self.assertIn("TEST BUILD", (self.drive / "arc/system/VERSION.txt").read_text())

        self.set_status("pend", "excluded-licence")   # its publisher is dropped
        code, out = self.assemble()
        self.assertEqual(code, 1, "leftover files must be reported")
        self.assertNotIn(B, self.checksums(self.drive))

        code, out = quiet(mirror.main, ["--master", str(self.drive), "--copy", str(self.copy)])
        self.assertEqual(code, 0, out)
        self.assertTrue((self.copy / A).exists())
        self.assertFalse((self.copy / B).exists())

        code, out = self.assemble("--prune")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.drive / B).exists())

    def test_version_log_keeps_history(self):
        self.assemble("--note", "first")
        self.assemble("--note", "second")
        text = (self.drive / "arc/system/VERSION.txt").read_text(encoding="utf-8")
        self.assertLess(text.index("Changes: second"), text.index("Changes: first"))

    def test_mirror_catches_damage_on_the_copy(self):
        self.assemble()
        quiet(mirror.main, ["--master", str(self.drive), "--copy", str(self.copy)])
        target = self.copy / A
        st = target.stat()
        data = bytearray(target.read_bytes())
        data[10] ^= 0xFF
        target.write_bytes(data)
        os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
        code, out = quiet(mirror.main, ["--master", str(self.drive), "--copy", str(self.copy)])
        self.assertEqual(code, 1)
        self.assertIn("DAMAGED", out)


def add_server(self):
    """Stage and catalogue a signed kiwix-tools archive (fake server)."""
    import zipfile
    p = self.staging / self.ZIP
    p.parent.mkdir(parents=True)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("kiwix-tools_win-x86_64-9.9.9/kiwix-serve.exe", b"MZ fake server")
        z.writestr("../evil.txt", b"must not escape the target folder")
    body = p.read_bytes()
    state_path = self.staging / ".download-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state[self.ZIP] = {"size": len(body), "mtime_ns": p.stat().st_mtime_ns,
                       "sha256": hashlib.sha256(body).hexdigest()}
    state_path.write_text(json.dumps(state), encoding="utf-8")
    with open(self.catalog, "a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n").writerow(
            row(id="T9-001", title="Kiwix", publisher="ok", folder=self.ZIP, format="zip",
                tier="9", bundle="core", reviewer="owner 2026-11-20", shelf="software", audience="all"))


class LibraryServerTest(Fixture):
    """A signed kiwix-tools archive: unpacked next to itself, launchers added."""
    ZIP = "arc/software/windows/kiwix-tools_win-x86_64-9.9.9.zip"

    def setUp(self):
        super().setUp()
        add_server(self)

    def test_server_unpacked_and_launchers_added(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.drive / "arc/software/windows/kiwix/kiwix-serve.exe").read_bytes(),
                         b"MZ fake server")
        self.assertFalse((self.drive / "arc/software/windows/evil.txt").exists())
        bat = (self.drive / BAT).read_bytes()
        self.assertEqual(bat.count(b"\n"), bat.count(b"\r\n"), "Windows launcher needs CRLF")
        self.assertIn(b"arc\\software\\windows\\kiwix\\kiwix-serve.exe", bat, "the plain way, if PowerShell can't")
        self.assertIn(b"arc\\system\\open-knowledge-arc.ps1", bat)
        ps1 = (self.drive / PS1).read_bytes()
        self.assertEqual(ps1.count(b"\n"), ps1.count(b"\r\n"), "PowerShell script needs CRLF")
        self.assertTrue(ps1.isascii(), "Windows PowerShell 5.1 reads a file without a BOM in the local code page")
        self.assertIn(b"arc\\software\\windows\\kiwix\\kiwix-serve.exe", ps1)
        self.assertIn(b"arc/open-knowledge-arc.sh", (self.drive / COMMAND).read_bytes())
        self.assertNotIn(b"\r\n", (self.drive / SH).read_bytes())
        self.assertIn("1 Open Knowledge Arc (Windows)", (self.drive / HTML).read_text(encoding="utf-8"))

    def test_sharing_over_wifi_is_a_separate_launcher_inside_arc(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        main = (self.drive / BAT).read_bytes()
        self.assertIn(b'set "ADDRESS=127.0.0.1"', main, "the everyday launcher stays on this computer")
        self.assertIn(b'if "%ARC_SHARE%"=="1" set "ADDRESS=all"', main)
        self.assertIn(b"-i %ADDRESS%", main)
        self.assertIn(b"if ($env:ARC_SHARE -eq '1') { $a += '-Share' }", main)
        ps1 = (self.drive / PS1).read_bytes()
        self.assertIn(b"$address = if ($Share) { 'all' } else { '127.0.0.1' }", ps1)
        share = (self.drive / "arc/Share over Wi-Fi (Windows).bat").read_bytes()
        self.assertEqual(share.count(b"\n"), share.count(b"\r\n"), "Windows launcher needs CRLF")
        self.assertIn(b'call "%~dp0..\\1 Open Knowledge Arc (Windows).bat"', share)
        mac = (self.drive / "arc/Share over Wi-Fi (Mac).command").read_bytes()
        self.assertIn(b'open-knowledge-arc.sh" --share', mac)
        sh = (self.drive / SH).read_bytes()
        self.assertIn(b'"$KIWIX" -i "$ADDRESS"', sh)
        self.assertIn("Share it over Wi-Fi", (self.drive / "arc/site/keep.html").read_text(encoding="utf-8"))

    def test_the_card_to_print(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        card = (self.drive / "arc/site/card.html").read_text(encoding="utf-8")
        self.assertIn("@page { size: 105mm 148mm", card, "A6")
        self.assertIn('<td class="num">112</td>', card)
        self.assertIn("<b>1 Open Knowledge Arc (Windows)</b>", card)
        self.assertIn("<b>2 If nothing opens</b>", card)
        self.assertIn("MAINTENANCE.txt", card)
        self.assertIn('class="sticker">Offline library: double-click 1 Open Knowledge Arc', card)
        self.assertIn("Core edition. Built:", card)
        self.assertNotIn("<script", card)
        self.assertIn('href="card.html"', (self.drive / "arc/site/keep.html").read_text(encoding="utf-8"))

    def test_print_a_paper_copy(self):
        (self.fd / "paper-books.csv").write_text("title,why\nA field guide,BOOK-MARKER none on the drive\n",
                                                 encoding="utf-8")
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        paper = (self.drive / "arc/site/paper.html").read_text(encoding="utf-8")
        first, more = paper.split("<h2>Then, if you can print more</h2>")
        self.assertIn('href="../guides/home/a_signed_2026.pdf"', first.split("<h2>First: the essentials</h2>")[1])
        self.assertIn('href="../guides/home/b_pending_2026.pdf"', more)
        self.assertIn("1 guide, 12 pages (6 sheets", paper)
        self.assertIn('<td class="n">3</td><td class="n">3</td>', more, "running total per set")
        self.assertIn('href="card.html"', paper)
        self.assertIn("BOOK-MARKER", paper)
        self.assertNotIn("<script", paper)
        for linked_from in ("keep", "how"):
            self.assertIn('href="paper.html"', (self.drive / f"arc/site/{linked_from}.html").read_text(encoding="utf-8"))
        text =(self.drive / TXT).read_text(encoding="utf-8")
        self.assertIn("TO PRINT FIRST (paper needs no power), 12 pages:", text)
        self.assertIn("Signed, 12 pages", text)

    def test_no_paper_page_without_marked_guides(self):
        with open(self.catalog, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            r["paper"] = ""
        with open(self.catalog, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertFalse((self.drive / "arc/site/paper.html").exists())
        self.assertNotIn("paper.html", (self.drive / "arc/site/keep.html").read_text(encoding="utf-8"))

    def test_maintenance_guide_is_for_a_stranger(self):
        guide = (Path(assemble.DRIVE_FILES) / "MAINTENANCE.txt").read_text(encoding="utf-8")
        self.assertNotIn("family", guide.lower())
        for must in ("exFAT", "FAT32", "Share over Wi-Fi (Windows)", "--bundle all", "--bundle pocket",
                     "knowledge-arc_en_all.zim", "The card to print", "Print a paper copy"):
            self.assertIn(must, guide)
        self.assertLessEqual(max(len(line) for line in guide.splitlines() if "python scripts" not in line), 78)

    def test_if_nothing_opens_names_the_launchers_with_no_script(self):
        real = arczim.available
        arczim.available = lambda: (False, "skipped")   # no arc collection
        try:
            code, out = self.assemble()
        finally:
            arczim.available = real
        self.assertEqual(code, 0, out)
        page = (self.drive / HTML).read_text(encoding="utf-8")
        self.assertIn('<section class="panel" id="nothing-opens"><h2>If nothing opens</h2>', page)
        # Only launchers whose library program is on the drive are named: here, Windows.
        self.assertIn("double-click <b>1 Open Knowledge Arc (Windows)</b> at the top of the drive", page)
        self.assertNotIn("<b>1 Open Knowledge Arc (Mac)</b>", page, "no Mac server in this fixture")
        self.assertNotIn("Already open on this computer?", page, "no arc collection: nothing to go to")
        self.assertNotIn("<script", page, "rule 4: no script on this page (25 Nov 2026)")
        self.assertIn("<title>If nothing opens · Knowledge Arc</title>", page)
        for rel in frontdoor.pages(self.drive)[1:]:
            text = (self.drive / rel).read_text(encoding="utf-8")
            if rel == SEARCH:   # rule 4: the drive's own search page, inline only
                self.assertEqual(text.count("<script"), 1, rel)
                self.assertEqual(text.count("<script>"), 1, rel)
            else:
                self.assertNotIn("<script", text, rel)
            # No arc collection: searches go to the library's home page and
            # collections to their own address, never to pages that are not there.
            self.assertNotIn("/site/search.html", text, rel)
            self.assertNotIn("/site/read.html", text, rel)
        topic = (self.drive / "arc/site/topic-S2.html").read_text(encoding="utf-8")
        if "Search the full library</h2>" in topic:
            self.assertIn(f'href="{frontdoor.LIBRARY}/?q=', topic)

    def test_top_of_the_drive_holds_only_the_entry(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(p.name for p in self.drive.iterdir()), [COMMAND, BAT, HTML, "arc"])

    def test_rebuild_removes_the_old_way_in(self):
        foreign = "2 Open full library (Mac).command"
        self.assertIn(foreign, assemble.RETIRED)
        for rel in assemble.RETIRED:
            (self.drive / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.drive / rel).write_bytes(b"someone else's file" if rel == foreign   # not ours: kept
                                           else b"# Knowledge Arc: the old way in")
        code, out = self.assemble()
        self.assertEqual(code, 1, "the foreign file at the top is reported as a problem")
        self.assertIn("Unexpected things at the top of the drive (1)", out)
        for rel in assemble.RETIRED:
            self.assertEqual((self.drive / rel).exists(), rel == foreign, rel)
        self.assertIn(foreign, out, "reported as unexpected at the top")
        # A pocket copy refreshed by the offline scripts drops the same files.
        for script, sep in (("make-pocket-copy.ps1", "\\"), ("make-pocket-copy.sh", "/")):
            text = (assemble.LAUNCHERS / script).read_text(encoding="ascii")
            for rel in assemble.RETIRED:
                self.assertIn(rel.replace("/", sep), text, script)

    def test_recipe_copy_works_without_git_and_never_from_the_drive_itself(self):
        src = Path(self.tmp.name) / "recipe-copy"       # like arc/system/recipe: no .git
        (src / "scripts" / "__pycache__").mkdir(parents=True)
        (src / "scripts" / "assemble.py").write_text("x", encoding="utf-8")
        (src / "scripts" / "__pycache__" / "assemble.cpython-312.pyc").write_bytes(b"x")
        (src / "NEXT-SESSION.md").write_text("owner notes", encoding="utf-8")
        (src / "CLAUDE.md").write_text("local notes", encoding="utf-8")
        # A ZIP download where make-arc.py already ran: its .venv-build and a
        # working folder stay out; hidden files such as .gitignore come along.
        (src / ".venv-build" / "Lib").mkdir(parents=True)
        (src / ".venv-build" / "Lib" / "site.py").write_text("x", encoding="utf-8")
        (src / "staging").mkdir()
        (src / "staging" / "big.zim").write_bytes(b"x")
        (src / ".gitignore").write_text("*.zim", encoding="utf-8")
        self.assertEqual(assemble.copy_recipe(self.drive, src), 2)
        self.assertTrue((self.drive / assemble.RECIPE / ".gitignore").is_file())
        self.assertFalse((self.drive / assemble.RECIPE / ".venv-build").exists())
        self.assertFalse((self.drive / assemble.RECIPE / "staging").exists())
        recipe = self.drive / assemble.RECIPE
        self.assertTrue((recipe / "scripts" / "assemble.py").is_file())
        self.assertFalse((recipe / "scripts" / "__pycache__").exists())
        self.assertFalse((recipe / "NEXT-SESSION.md").exists())
        self.assertFalse((recipe / "CLAUDE.md").exists())
        with self.assertRaises(ValueError):
            assemble.copy_recipe(self.drive, recipe)
        self.assertTrue((recipe / "scripts" / "assemble.py").is_file(), "nothing deleted")

    def test_stray_files_at_the_top_are_reported_not_fingerprinted(self):
        self.drive.mkdir(parents=True)
        (self.drive / "old-notes.txt").write_text("someone's file", encoding="utf-8")
        code, out = self.assemble()
        self.assertEqual(code, 1, out)
        self.assertIn("old-notes.txt", out)
        self.assertTrue((self.drive / "old-notes.txt").exists(), "never deleted")
        self.assertNotIn("old-notes.txt", self.checksums(self.drive))

    def test_recipe_copied_without_owner_notes(self):
        self.assemble()
        recipe = self.drive / assemble.RECIPE
        self.assertTrue((recipe / "CONTRIBUTING.md").is_file())
        self.assertTrue((recipe / "catalog" / "catalog.csv").is_file())
        self.assertTrue((recipe / "scripts" / "assemble.py").is_file())
        self.assertFalse((recipe / "NEXT-SESSION.md").exists())
        self.assertIn(f"{assemble.RECIPE}/CONTRIBUTING.md", self.checksums(self.drive))
        self.assertFalse((recipe / "CLAUDE.md").exists())

    def add_zims(self):
        """One checked collection and one community collection."""
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        extra = [("T2-010", "arc/collections/medicine_en_all_2026-01.zim", "ok", "Medicine wiki"),
                 ("T2-011", "arc/collections/diy.stackexchange.com_en_all_2026-01.zim", "comm", "Home Q&A")]
        with open(self.catalog, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            for rid, rel, pub, title in extra:
                p = self.staging / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"ZIM\x04 fake " + rel.encode())
                state[rel] = {"size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns,
                              "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                w.writerow(row(id=rid, title=title, publisher=pub, folder=rel, format="zim",
                               tier="2", bundle="core", reviewer="owner 2026-11-20",
                               topic="H2", shelf="community" if pub == "comm" else "encyclopedias",
                               audience="all", job="depth"))
        state_path.write_text(json.dumps(state), encoding="utf-8")
        with open(self.publishers, "a", encoding="utf-8", newline="") as f:
            f.write("comm,item-review-required\n")

    def test_library_home_page_separates_community_answers(self):
        self.add_zims()
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        page = (self.drive / "arc/system/library-home.html").read_text(encoding="utf-8")
        main, community = page.split("Community answers", 1)
        self.assertIn('value="medicine_en_all_2026-01"', main)
        self.assertNotIn("stackexchange", main, "community books stay out of the main search")
        self.assertIn('value="diy.stackexchange.com_en_all_2026-01"', community)
        self.assertIn("not checked by experts", community)
        if (self.drive / "arc/site/knowledge-arc_en_all.zim").is_file():   # through the arc's reader
            self.assertIn('href="/content/knowledge-arc_en_all/site/read.html#medicine_en_all_2026-01"', page)
        else:
            self.assertIn('href="/content/medicine_en_all_2026-01"', page)
        # The inline script only trims damaged books; the static list is the fallback.
        self.assertIn('<li data-book="medicine_en_all_2026-01">', page)
        self.assertEqual(page.count("<script"), 1)
        for bad in ("http:", "https:", "src=", "//cdn", "<link"):
            self.assertNotIn(bad, page)

    def test_windows_firefox_left_packed_off_windows_and_unpacked_by_the_launcher(self):
        exe = "arc/software/windows/firefox-setup-9.9.9esr.exe"
        p = self.staging / exe
        p.write_bytes(b"MZ fake installer")
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state[exe] = {"size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns,
                      "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        state_path.write_text(json.dumps(state), encoding="utf-8")
        with open(self.catalog, "a", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n").writerow(
                row(id="T9-006", title="Firefox", publisher="ok", folder=exe, format="exe",
                    tier="9", bundle="core", reviewer="owner", shelf="software", audience="all"))
        saved = assemble.can_unpack_firefox
        assemble.can_unpack_firefox = lambda: False   # a build on a Mac or Linux
        try:
            code, out = self.assemble()
        finally:
            assemble.can_unpack_firefox = saved
        self.assertEqual(code, 0, out)
        self.assertIn("stays packed", out)
        self.assertTrue((self.drive / exe).is_file())
        bat = (self.drive / BAT).read_bytes()
        self.assertIn(b'arc\\software\\windows\\firefox-setup-*.exe', bat)
        # /ExtractDir takes no quotes or spaces: the short name, and a check for spaces.
        self.assertIn(b'for %%T in ("%TEMP%") do set "FFDIR=%%~sT\\', bat)
        self.assertIn(b'if "!FFDIR: =!"=="!FFDIR!" (', bat)
        self.assertIn(b' /ExtractDir=!FFDIR! ', bat)

    def test_each_program_unpacks_where_its_launcher_looks(self):
        t = assemble.unpack_target
        self.assertEqual(t("arc/software/linux/firefox-153.7.0esr.tar.xz"), ("arc/software/linux/firefox", "tree"))
        self.assertIsNone(t("arc/software/mac/firefox-153.7.0esr.dmg"), "the Mac disk image stays as it is")
        self.assertEqual(t("arc/software/windows/firefox-setup-153.7.0esr.exe")[1], "firefox-exe")
        self.assertIsNone(t("arc/software/android/kiwix-android-4.0.1.apk"))
        self.assertIsNone(t("arc/software/linux/kiwix-desktop_x86_64_2.5.1.appimage"))

    @unittest.skipUnless(os.name == "nt", "Mozilla's installer runs only on Windows")
    def test_firefox_unpacks_through_a_folder_without_spaces(self):
        # See unpack_firefox_installer: /ExtractDir takes no spaces, and both
        # TEMP and the drive's path may have some.
        seen = []

        def installer(args, **kw):   # stands in for Mozilla's installer
            seen.append(args[1])
            out = Path(args[1].split("=", 1)[1]) / "core"
            out.mkdir(parents=True)
            (out / "firefox.exe").write_bytes(b"ff")

        with tempfile.TemporaryDirectory(prefix="a temp ") as temp, \
                tempfile.TemporaryDirectory(prefix="a drive ") as drive:
            target = Path(drive) / "arc" / "software" / "windows" / "firefox"
            target.parent.mkdir(parents=True)
            saved = assemble.subprocess.run, tempfile.tempdir
            assemble.subprocess.run, tempfile.tempdir = installer, temp
            try:
                if " " in str(assemble.short_path(Path(temp))):
                    self.skipTest("this computer keeps no short names for TEMP")
                assemble.unpack_firefox_installer(Path("setup.exe"), target)
                self.assertNotIn(" ", seen[0])
                self.assertEqual((target / "firefox.exe").read_bytes(), b"ff")
                self.assertEqual(list(Path(temp).iterdir()), [], "nothing left in TEMP")

                saved_short = assemble.short_path
                assemble.short_path = lambda p: p   # a computer with no short names
                try:
                    with self.assertRaises(OSError):
                        assemble.unpack_firefox_installer(Path("setup.exe"), target)
                finally:
                    assemble.short_path = saved_short
                self.assertEqual(len(seen), 1, "the installer never starts on a path with spaces")
            finally:
                assemble.subprocess.run, tempfile.tempdir = saved

    def test_linux_launcher_works_without_curl(self):
        self.assemble()
        sh = (self.drive / SH).read_text(encoding="utf-8")
        self.assertIn("if command -v curl >/dev/null 2>&1; then", sh)

    def test_tree_unpack_keeps_folders_and_refuses_escapes(self):
        import zipfile
        src = Path(self.tmp.name) / "app.zip"
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("app/app.exe", b"MZ")
            z.writestr("app/plugins/one.dll", b"MZ")
            z.writestr("app/../../escape.txt", b"no")
        out = Path(self.tmp.name) / "unpacked"
        assemble.unpack(src, out, "tree")
        self.assertEqual((out / "app.exe").read_bytes(), b"MZ", "the shared top folder is dropped")
        self.assertTrue((out / "plugins" / "one.dll").is_file(), "subfolders are kept")
        self.assertFalse((Path(self.tmp.name) / "escape.txt").exists())

    def test_launcher_opens_the_drives_firefox_and_fallbacks_are_listed(self):
        self.assemble()
        bat = (self.drive / BAT).read_bytes()
        self.assertIn(b"arc\\software\\windows\\firefox\\firefox.exe", bat)
        self.assertIn(b"-no-remote -profile", bat)
        ps1 = (self.drive / PS1).read_bytes()
        self.assertIn(b"arc\\software\\windows\\firefox\\firefox.exe", ps1)
        self.assertIn(b"'-no-remote', '-profile'", ps1)
        self.assertTrue((self.drive / "arc/software/firefox-user.js").is_file())
        self.assertIn(b"software/mac/firefox-*.dmg", (self.drive / SH).read_bytes())
        # A fake SumatraPDF next to the server: named on the How to use page.
        exe = self.drive / "arc/software/windows/sumatrapdf/SumatraPDF-9-64.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        self.assemble()
        how = (self.drive / "arc/site/how.html").read_text(encoding="utf-8")
        self.assertIn("The guides (PDFs) will not open", how)
        self.assertIn("arc &gt; software &gt; windows &gt; sumatrapdf &gt; SumatraPDF-9-64.exe", how)

    def test_each_file_fingerprinted_once(self):
        self.assemble()
        paths = [line[66:] for line in
                 (self.drive / assemble.CHECKSUMS).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertIn(self.ZIP, paths)
        self.assertIn("arc/software/windows/kiwix/kiwix-serve.exe", paths)

    APK = "arc/software/android/kiwix-android-9.9.9.apk"

    def add_apk(self):
        p = self.staging / self.APK
        p.parent.mkdir(parents=True)
        p.write_bytes(b"PK\x03\x04 fake android app")
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state[self.APK] = {"size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns,
                           "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        state_path.write_text(json.dumps(state), encoding="utf-8")
        with open(self.catalog, "a", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n").writerow(
                row(id="T9-005", title="Kiwix Android", publisher="ok", folder=self.APK, format="apk",
                    tier="9", bundle="core", reviewer="owner 2026-11-20", shelf="software", audience="all"))

    def test_android_app_copied_as_is_and_explained(self):
        self.add_apk()
        self.add_zims()
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.drive / self.APK).read_bytes(), b"PK\x03\x04 fake android app")
        self.assertFalse((self.drive / "arc/software/android/kiwix").exists(), "an APK is not unpacked")
        self.assertIn(self.APK, (self.drive / assemble.CHECKSUMS).read_text(encoding="utf-8"))
        page = (self.drive / "arc/site/how.html").read_text(encoding="utf-8")
        txt = (self.drive / TXT).read_text(encoding="utf-8-sig")
        self.assertIn("Android phone or tablet", page)
        self.assertIn("kiwix-android-9.9.9.apk", page)
        self.assertIn("<code>arc/collections</code>", page)
        self.assertIn("arc > software > android > kiwix-android-9.9.9.apk", txt)
        self.assertIn("arc > collections", txt)

    def test_no_android_line_without_app_or_collections(self):
        self.add_apk()          # app but no collections
        self.assemble()
        self.assertNotIn("Android", (self.drive / "arc/site/how.html").read_text(encoding="utf-8"))
        self.tmp.cleanup()
        self.setUp()
        self.add_zims()         # collections but no app
        self.assemble()
        self.assertNotIn("Android", (self.drive / "arc/site/how.html").read_text(encoding="utf-8"))

    def test_no_server_no_launchers(self):
        self.tmp.cleanup()
        Fixture.setUp(self)   # fresh fixture without the archive
        self.assemble()
        self.assertFalse((self.drive / BAT).exists())


class FrontDoorTest(Fixture):
    """The website: 1 START-HERE.html, arc/site/*.html and arc/START-HERE.txt."""

    def page(self, rel=HTML):
        return (self.drive / rel).read_text(encoding="utf-8")

    def txt(self):
        return (self.drive / TXT).read_text(encoding="utf-8-sig")

    def all_pages(self):
        return {rel: self.page(rel) for rel in frontdoor.pages(self.drive)}

    def add_pdfs(self, items):
        """items: (id, rel, title, tier, tags). Staged and catalogued, signed."""
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        with open(self.catalog, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            for rid, rel, title, tier, tags in items:
                p = self.staging / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"%PDF-1.4 " + rel.encode())
                state[rel] = {"size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns,
                              "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                w.writerow(row(id=rid, title=title, publisher="ok", folder=rel, format="pdf",
                               tier=tier, bundle="core", reviewer="owner 2026-11-21",
                               **{"shelf": "guides", "audience": "all", "job": "primary", **tags}))
        state_path.write_text(json.dumps(state), encoding="utf-8")

    def test_the_copy_says_which_edition_it_is(self):
        self.assemble()   # --bundle core
        self.assertIn('Core edition</a>.', self.page())
        about = self.page("arc/site/about.html")
        self.assertIn('<h2 id="editions">', about)
        self.assertIn("<b>Core edition</b> <b>(this copy)</b>", about)
        for name in ("Pocket edition", "Standard edition", "Full edition"):
            self.assertIn(f"<b>{name}</b>:", about)

    def test_one_page_per_subject_and_topic(self):
        self.assemble()
        pages = frontdoor.pages(self.drive)
        self.assertEqual(pages[0], HTML)
        subjects = [s["id"] for s in frontdoor.read(frontdoor.cl.SUBJECTS)]
        topics = [c["id"] for c in frontdoor.read(frontdoor.cl.COVERAGE)]
        for s in subjects:
            self.assertIn(f"arc/site/subject-{s}.html", pages)
        for c in topics:
            self.assertIn(f"arc/site/topic-{c}.html", pages)
        self.assertEqual(self.page().count('<a class="tile'), len(subjects))

    def test_every_link_resolves_to_a_file_on_the_drive(self):
        for extra in ((), ("--allow-pending",)):
            self.assemble(*extra)
            for rel, text in self.all_pages().items():
                links = frontdoor.links_in(text, rel)
                self.assertTrue(links, rel)
                for target in links:
                    self.assertTrue((self.drive / target).is_file(), f"broken link {target} in {rel} ({extra})")

    def test_search_page_finds_guides_with_nothing_started(self):
        import posixpath
        from urllib.parse import unquote
        self.assemble()
        text = self.page(SEARCH)
        data = json.loads(text.split("var ARC_INDEX = ", 1)[1].split(";\n(function", 1)[0])
        titles = {e["t"] for e in data}
        self.assertIn("Signed", titles)
        self.assertIn("Drinking water and sanitation", titles, "topics are found too")
        self.assertIn("Signed guide", titles, "and the first-aid style 'where to look' entries")
        for e in data:
            if e["u"].startswith("http://127.0.0.1:8642/"):
                continue
            target = posixpath.normpath(posixpath.join("arc/site", unquote(e["u"].split("#")[0])))
            self.assertTrue((self.drive / target).is_file(), e)
        # Every other page reaches it with a plain form, no script.
        for rel in (HTML, "arc/site/about.html"):
            self.assertIn('method="get" role="search"', self.page(rel))
        self.assertIn('action="arc/site/search.html"', self.page(HTML))
        self.assertIn('action="search.html"', self.page("arc/site/about.html"))

    def test_no_external_references(self):
        self.assemble("--allow-pending")
        for rel, text in self.all_pages().items():
            for bad in ("https:", "@import", "url(", "src="):
                self.assertNotIn(bad, text, rel)
            # Rule 4: on the drive's own pages, an inline script only in search.html.
            self.assertEqual(text.count("<script"), 1 if rel == SEARCH else 0, rel)
            # The only absolute address is the full library on this computer.
            self.assertEqual(text.count("http:"), text.count("http://127.0.0.1:8642"), rel)

    def test_normal_build_has_every_item_and_no_drafts(self):
        self.assemble()
        texts = list(self.all_pages().values()) + [self.txt()]
        for text in texts:
            self.assertNotIn("DRAFT-MARKER", text)
            self.assertNotIn("TEST BUILD", text)
        self.assertIn("Pending guide", self.page("arc/site/topic-S2.html"), "unsigned items are listed too")
        self.assertIn(A.split("/")[-1] + "#page=3", self.page("arc/site/topic-S2.html"))

    def test_checked_notes_show_once_under_their_topic(self):
        self.assemble()
        self.assertEqual(sum(t.count("NOTE-MARKER") for t in self.all_pages().values()), 1)
        self.assertEqual(self.page("arc/site/topic-S2.html").count("NOTE-MARKER"), 1)
        self.assertEqual(self.txt().count("NOTE-MARKER"), 1)
        self.assertNotIn("DRAFT, not checked", self.page("arc/site/topic-S2.html"))

    def test_note_only_situation_shows_under_its_topic(self):
        with open(self.fd / "situations.csv", "a", encoding="utf-8") as f:
            f.write("09,No phone or internet,C1,,,,test\n")
        (self.fd / "notes" / "09_radio.txt").write_text("RADIO-MARKER listen to the radio", encoding="utf-8")
        self.assemble()
        self.assertEqual(self.page("arc/site/topic-C1.html").count("RADIO-MARKER"), 1)
        self.assertEqual(self.txt().count("RADIO-MARKER"), 1)

    def test_first_aid_topic_has_numbers_and_its_start_here_items(self):
        manual = "arc/guides/health/first-aid-manual_2025.pdf"
        sheet = "arc/guides/home/water-sheet_2024.pdf"
        self.add_pdfs([("T1-001", manual, "MANUAL-MARKER", "1", {"topic": "S1"}),
                       ("T1-002", sheet, "SHEET-MARKER", "1", {"topic": "S2", "label": "SHEET-LABEL"})])
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        s1 = self.page("arc/site/topic-S1.html")
        self.assertIn("All emergencies", s1, "the numbers table")
        self.assertLess(s1.index("Start here"), s1.index("MANUAL-MARKER"))
        self.assertNotIn("SHEET", s1)
        s2 = self.page("arc/site/topic-S2.html")
        self.assertIn("SHEET-LABEL", s2, "the label is shown instead of the title")
        self.assertNotIn("SHEET-MARKER", s2)
        self.assertIn("topic-S1.html", self.page(), "the home page points to first aid")

    def test_reading_books_on_their_topic_in_catalog_order(self):
        guide = "arc/guides/learning/learning-to-read/guide_2007.pdf"
        book = "arc/guides/learning/learning-to-read/book-01_2016.pdf"
        other = "arc/guides/science/maths_2020.pdf"
        self.add_pdfs([("T3-001", guide, "GUIDE-MARKER phonics guide", "3", {"topic": "T2"}),
                       ("T3-002", book, "BOOK-MARKER book 1", "3", {"topic": "T2", "audience": "children",
                                                                     "shelf": "books"}),
                       ("T3-003", other, "MATHS-MARKER", "3", {"topic": "U3"})])
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        t2 = self.page("arc/site/topic-T2.html")
        self.assertIn("Phase Three", t2, "the intro with the phase mapping")
        self.assertLess(t2.index("GUIDE-MARKER"), t2.index("BOOK-MARKER"))
        self.assertNotIn("MATHS-MARKER", t2)
        self.assertIn("MATHS-MARKER", self.page("arc/site/topic-U3.html"))
        self.assertIn("BOOK-MARKER", self.page("arc/site/children.html"))
        self.assertIn("BOOK-MARKER", self.page("arc/site/shelf-books.html"))
        self.assertIn("arc > guides > learning > learning-to-read > book-01_2016.pdf", self.txt())
        a_z = self.page("arc/site/a-z.html")
        self.assertLess(a_z.index("BOOK-MARKER"), a_z.index("MATHS-MARKER"))

    def test_big_topics_are_split_into_sections(self):
        self.add_pdfs([("T2-201", "arc/guides/food/pigs_2020.pdf", "PIGS-MARKER", "2",
                        {"topic": "F2", "section": "Pigs"}),
                       ("T2-202", "arc/guides/food/hens_2011.pdf", "HENS-MARKER", "2",
                        {"topic": "F2", "section": "Poultry"}),
                       ("T2-203", "arc/guides/food/misc_2011.pdf", "MISC-MARKER", "2",
                        {"topic": "F2", "job": "depth"})])
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        f2 = self.page("arc/site/topic-F2.html")
        # Sections follow coverage.csv's order (Poultry before Pigs), unsectioned items last.
        self.assertLess(f2.index(">Poultry</h2>"), f2.index("HENS-MARKER"))
        self.assertLess(f2.index("HENS-MARKER"), f2.index(">Pigs</h2>"))
        self.assertLess(f2.index(">Pigs</h2>"), f2.index("PIGS-MARKER"))
        self.assertLess(f2.index("PIGS-MARKER"), f2.index(">More on this topic</h2>"))
        self.assertLess(f2.index(">More on this topic</h2>"), f2.index("MISC-MARKER"))
        self.assertNotIn(">Bees</h2>", f2, "empty sections are left out")
        self.assertIn("[Poultry]", self.txt())

    def test_community_items_are_labelled(self):
        self.add_pdfs([("T2-090", "arc/guides/food/qa_2026.pdf", "QA-MARKER", "2",
                        {"topic": "F3", "shelf": "community", "job": "depth"})])
        self.assemble()
        f3 = self.page("arc/site/topic-F3.html")
        self.assertIn("not checked by experts", f3[f3.index("QA-MARKER"):])
        self.assertIn("not checked by experts", self.page("arc/site/shelf-community.html"))

    def test_note_for_an_unknown_situation_stops_the_build(self):
        (self.fd / "notes" / "99_orphan.txt").write_text("orphan", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.assemble()

    def test_unknown_situation_topic_stops_the_build(self):
        with open(self.fd / "situations.csv", "a", encoding="utf-8") as f:
            f.write("06,Water,ZZ,T2-001,1,x,test\n")
        with self.assertRaises(SystemExit):
            self.assemble()

    def test_test_build_shows_drafts_and_says_so(self):
        self.assemble("--allow-pending")
        self.assertIn("DRAFT-MARKER", self.page("arc/site/topic-S2.html"))
        self.assertIn("TEST BUILD", self.page())

    def test_site_is_fingerprinted_and_stale_pages_removed(self):
        (self.drive / "arc/site").mkdir(parents=True)
        (self.drive / "arc/site/old-page.html").write_text("stale", encoding="utf-8")
        self.assemble()
        sums = self.checksums(self.drive)
        for rel in (HTML, TXT, "arc/site/topic-S2.html", "arc/site/about.html"):
            self.assertIn(rel, sums)
        self.assertFalse((self.drive / "arc/site/old-page.html").exists())

    def test_maintenance_guide_on_drive_and_linked(self):
        self.assemble()
        raw = (self.drive / "arc/system/MAINTENANCE.txt").read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), "Notepad-friendly line endings")
        keep = "arc/site/keep.html"
        self.assertIn("arc/system/MAINTENANCE.txt", frontdoor.links_in(self.page(keep), keep))
        self.assertIn("arc/system/MAINTENANCE.txt", self.checksums(self.drive))

    def test_text_version_uses_windows_line_endings(self):
        self.assemble()
        raw = (self.drive / TXT).read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_unknown_situation_id_fails(self):
        with open(self.fd / "situations.csv", "a", encoding="utf-8") as f:
            f.write("09,Typo,S1,T9-999,1,x,test\n")
        with self.assertRaises(SystemExit):
            self.assemble()


ARC_ZIM = f"arc/site/{arczim.FILE_NAME}"


def zim_entries(zim):
    return [zim.get_entry_by_id(i) for i in range(zim.all_entry_count)]


def forwards_to(zim, path):
    """(part book, path) a PDF's page in the arc's main book forwards to."""
    import re
    from urllib.parse import unquote
    item = zim.get_entry_by_path(path).get_item()
    html = bytes(item.content).decode("utf-8")
    assert item.mimetype == "text/html", item.mimetype
    assert "location.hash" in html, "keeps #page=n"
    m = re.search(r'href="/content/([^/"]+)/([^"]+)"', html)
    return unquote(m.group(1)), unquote(m.group(2))


def assert_every_pdf_reaches_its_part(test, zim, site):
    """No PDF bytes in the main book; each PDF's page there forwards to a part
    book in site that holds the PDF. Returns the part books used."""
    from libzim.reader import Archive
    pdfs = [e.path for e in zim_entries(zim) if e.path.endswith(".pdf") and not e.is_redirect]
    test.assertTrue(pdfs)
    opened = {}
    for path in pdfs:
        book, target = forwards_to(zim, path)
        test.assertEqual(target, path)
        test.assertTrue(book.startswith(arczim.PART_PREFIX), book)
        if book not in opened:
            opened[book] = Archive(str(site / f"{book}.zim"))
        test.assertEqual(opened[book].get_entry_by_path(path).get_item().mimetype, "application/pdf", path)
    return set(opened)


@unittest.skipUnless(arczim.available()[0], "libzim and pypdf not installed (requirements-build.txt)")
class ArcCollectionTest(LibraryServerTest):
    """The arc's own collection: the website served by the library, with the
    guides inside. Runs only where the optional build packages are installed."""

    def build(self):
        self.add_zims()
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        from libzim.reader import Archive
        return Archive(str(self.drive / ARC_ZIM))

    def test_collection_holds_the_pages_and_the_guides(self):
        zim = self.build()
        self.assertEqual(zim.main_entry.get_item().path, "index.html")
        for path in ("site/topic-S2.html", "site/about.html", "guides/home/a_signed_2026.pdf",
                     "guides/home/a_signed_2026.pdf.html", "system/CATALOG.csv"):
            self.assertTrue(zim.has_entry_by_path(path), path)
        # The PDF itself is in a part book; its path in the main book forwards there.
        book, path = forwards_to(zim, "guides/home/a_signed_2026.pdf")
        self.assertEqual((book, path), (arczim.PART_PREFIX + "home-more", "guides/home/a_signed_2026.pdf"))
        self.assertEqual(self.part_bytes(book, path), (self.drive / A).read_bytes())
        self.assertTrue(zim.has_fulltext_index)
        search = bytes(zim.get_entry_by_path("site/search.html").get_item().content).decode("utf-8")
        self.assertNotIn("8643", search, "no search by meaning on this drive: no link to it")
        guide = bytes(zim.get_entry_by_path("guides/home/a_signed_2026.pdf.html").get_item().content).decode("utf-8")
        self.assertIn('href="a_signed_2026.pdf"', guide, "the guide page opens its PDF")

    def part_bytes(self, book, path):
        from libzim.reader import Archive
        part = Archive(str(self.drive / f"arc/site/{book}.zim"))
        return bytes(part.get_entry_by_path(path).get_item().content)

    def test_every_pdf_link_reaches_its_part(self):
        zim = self.build()
        books = assert_every_pdf_reaches_its_part(self, zim, self.drive / "arc/site")
        on_drive = {p.stem for p in (self.drive / "arc/site").glob("*.zim")} - {arczim.BOOK}
        self.assertEqual(books, on_drive, "every part is used, none is missing")
        from libzim.reader import Archive
        for book in books:
            part = Archive(str(self.drive / f"arc/site/{book}.zim"))
            self.assertEqual(part.main_entry.get_item().path, "index.html")
            self.assertFalse(part.has_fulltext_index, "searched through the main book")
            self.assertEqual(bytes(part.get_metadata("Name")).decode(), book)

    def test_a_full_part_continues_in_the_next(self):
        sizes = sorted(p.stat().st_size for p in (self.staging / "arc/guides").rglob("*.pdf"))
        real = arczim.PART_LIMIT
        arczim.PART_LIMIT = sizes[-1]   # one big file per part at most
        try:
            zim = self.build()
        finally:
            arczim.PART_LIMIT = real
        books = assert_every_pdf_reaches_its_part(self, zim, self.drive / "arc/site")
        self.assertIn(arczim.PART_PREFIX + "home-more-2", books)
        for book in books:
            from libzim.reader import Archive
            part = Archive(str(self.drive / f"arc/site/{book}.zim"))
            held = sum(e.get_item().size for e in zim_entries(part) if e.path.endswith(".pdf"))
            self.assertLessEqual(held, sizes[-1], book)

    def test_planning_the_parts(self):
        folder = Path(self.tmp.name) / "plan"
        folder.mkdir(parents=True)
        files = []
        for name, size in (("a.pdf", 50), ("b.pdf", 60), ("c.pdf", 40), ("d.pdf", 10)):
            (folder / name).write_bytes(b"x" * size)
            files.append((f"guides/food/{name}", folder / name))
        pocket = {"guides/food/d.pdf"}
        plan = arczim.plan_parts(files, lambda p: ("food", p in pocket), limit=100)
        self.assertEqual(plan, {"guides/food/a.pdf": arczim.PART_PREFIX + "food-more",
                                "guides/food/b.pdf": arczim.PART_PREFIX + "food-more-2",
                                "guides/food/c.pdf": arczim.PART_PREFIX + "food-more-2",
                                "guides/food/d.pdf": arczim.PART_PREFIX + "food"})
        with self.assertRaisesRegex(RuntimeError, "more than one part"):
            arczim.plan_parts(files, lambda p: ("food", False), limit=55)
        self.assertEqual(arczim.part_title(arczim.PART_PREFIX + "maps-radio-more-2"),
                         "Knowledge Arc guides: maps and radio, bigger editions, part 2 (PDF files)")
        self.assertEqual(arczim.part_title(arczim.PART_PREFIX + "health"),
                         "Knowledge Arc guides: health (PDF files)")

    def test_served_pages_link_inside_the_collection_or_to_the_server(self):
        import re
        from urllib.parse import unquote
        import posixpath
        zim = self.build()
        for entry_path in ("index.html", "site/topic-S2.html", "site/topic-H2.html", "site/shelf-community.html"):
            html = bytes(zim.get_entry_by_path(entry_path).get_item().content).decode("utf-8")
            self.assertNotIn("http:", html, f"{entry_path}: no absolute addresses when served")
            for h in re.findall(r'href="([^"]+)"', html):
                if h.startswith(("#", "/")):
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(entry_path),
                                                           unquote(h.split("#")[0].split("?")[0])))
                self.assertTrue(zim.has_entry_by_path(target), f"{entry_path} -> {target}")
        home = bytes(zim.get_entry_by_path("index.html").get_item().content).decode("utf-8")
        self.assertEqual(home.count("<script"), 2, "the colours switch and the library check")
        self.assertEqual(home.count("<script>"), 2, "inline only (rule 4)")
        self.assertIn('href="read.html?from=topic-H2.html#medicine_en_all_2026-01"', bytes(
            zim.get_entry_by_path("site/topic-H2.html").get_item().content).decode("utf-8"))

    def stage_real_zim(self, rel, paths):
        """Replace a staged fake collection with a real ZIM holding these
        article paths (libzim), and record it as downloaded."""
        import shutil
        from libzim.writer import Creator, Item, StringProvider, Hint

        class Page(Item):
            def __init__(s, path):
                super().__init__()
                s.p = path
            def get_path(s): return s.p
            def get_title(s): return s.p
            def get_mimetype(s): return "text/html"
            def get_contentprovider(s): return StringProvider(f"<html><body><h1>{s.p}</h1></body></html>")
            def get_hints(s): return {Hint.FRONT_ARTICLE: True}

        zim_file = self.staging / rel
        zim_file.unlink()
        with Creator(str(zim_file)).config_indexing(False, "eng") as c:
            c.set_mainpath(paths[0])
            for k, v in {"Name": zim_file.stem, "Title": "Test", "Language": "eng", "Creator": "t",
                         "Publisher": "t", "Date": "2026-01-01", "Description": "test"}.items():
                c.add_metadata(k, v)
            for path in paths:
                c.add_item(Page(path))
        for left in zim_file.parent.glob(zim_file.name + "_*"):   # libzim's working files
            shutil.rmtree(left, ignore_errors=True) if left.is_dir() else left.unlink()
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state[rel] = {"size": zim_file.stat().st_size, "mtime_ns": zim_file.stat().st_mtime_ns,
                      "sha256": hashlib.sha256(zim_file.read_bytes()).hexdigest()}
        state_path.write_text(json.dumps(state), encoding="utf-8")

    def test_deeplinks_are_checked_against_the_collection(self):
        """Step 5: a topic shows the checked articles of frontdoor/deeplinks.csv
        that this drive's collection really holds (read with libzim), each
        opening in the reader; an article the collection lacks is left out
        and reported."""
        (self.fd / "deeplinks.csv").write_text(
            "topic,items,path,label,checked\n"
            "H2,T2-010,Burn,Burns,25 Nov 2026 test\n"
            "H2,T2-010,Missing_page,Not in this version,25 Nov 2026 test\n", encoding="utf-8")
        self.add_zims()
        self.stage_real_zim("arc/collections/medicine_en_all_2026-01.zim", ["Burn"])
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertIn("NOTE: 1 checked article link(s) left out", out)
        self.assertIn("H2 Missing_page", out)
        from libzim.reader import Archive
        zim = Archive(str(self.drive / ARC_ZIM))
        topic = bytes(zim.get_entry_by_path("site/topic-H2.html").get_item().content).decode("utf-8")
        self.assertIn('<h2>In the encyclopedias</h2>', topic)
        self.assertIn('href="read.html?from=topic-H2.html#medicine_en_all_2026-01/Burn"><b>Burns</b>', topic)
        self.assertNotIn("Missing_page", topic)
        del zim
        file_topic = (self.drive / "arc/site/topic-H2.html").read_text(encoding="utf-8")
        self.assertIn(f'{frontdoor.LIBRARY}/content/{arczim.BOOK}/site/read.html?from=topic-H2.html'
                      '#medicine_en_all_2026-01/Burn', file_topic)

    def test_deeplinks_fall_back_to_the_next_collection(self):
        """items "A;B": an article the first collection lacks opens in the
        next one that holds it (the pocket edition's Wikipedia holds fewer
        articles than the full one); one neither holds is left out."""
        (self.fd / "deeplinks.csv").write_text(
            "topic,items,path,label,checked\n"
            "H2,T2-011;T2-010,Only_in_second,Found in the second,25 Nov 2026 test\n"
            "H2,T2-011;T2-010,In_neither,In neither,25 Nov 2026 test\n", encoding="utf-8")
        self.add_zims()
        self.stage_real_zim("arc/collections/diy.stackexchange.com_en_all_2026-01.zim", ["Something_else"])
        self.stage_real_zim("arc/collections/medicine_en_all_2026-01.zim", ["Only_in_second"])
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertIn("NOTE: 1 checked article link(s) left out", out)
        self.assertIn("H2 In_neither", out)
        self.assertNotIn("H2 Only_in_second", out)
        topic = (self.drive / "arc/site/topic-H2.html").read_text(encoding="utf-8")
        self.assertIn("#medicine_en_all_2026-01/Only_in_second", topic)
        self.assertNotIn("diy.stackexchange.com_en_all_2026-01/Only_in_second", topic)
        self.assertNotIn("In_neither", topic)

    def stage_pdf(self, texts):
        """Stage guide A as a real PDF with one page per text ("" = a page with
        no text, like a scan), recorded as downloaded. Returns its bytes."""
        body = []
        for n, text in enumerate(texts):
            stream = f"BT /F1 12 Tf 60 780 Td ({text}) Tj ET".encode("latin-1") if text else b""
            body.append((b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                         b"/Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * n),
                         b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"))
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [4 0 R 6 0 R] /Count 2 >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        for page, content in body:
            objs += [page, content]
        out = io.BytesIO()
        out.write(b"%PDF-1.4\n")
        offsets = []
        for i, o in enumerate(objs, 1):
            offsets.append(out.tell())
            out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
        xref = out.tell()
        out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
        for o in offsets:
            out.write(b"%010d 00000 n \n" % o)
        out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
        (self.staging / A).write_bytes(out.getvalue())
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state[A] = {"size": len(out.getvalue()), "mtime_ns": (self.staging / A).stat().st_mtime_ns,
                    "sha256": hashlib.sha256(out.getvalue()).hexdigest()}
        state_path.write_text(json.dumps(state), encoding="utf-8")
        return out.getvalue()

    def test_guides_are_searchable_page_by_page(self):
        """B1: each page of a guide with text becomes its own search entry,
        opening the guide at that page; the guide's own entry keeps its name."""
        self.stage_pdf(["Page one tells how to boil water for one full minute before drinking it safely at home.",
                        "Page two explains chlorine bleach doses: two drops per litre, then wait thirty minutes."])
        zim = self.build()
        guide = A[len("arc/"):]
        for n in (1, 2):
            self.assertTrue(zim.has_entry_by_path(f"{guide}.p{n}.html"), n)
        page2 = bytes(zim.get_entry_by_path(f"{guide}.p2.html").get_item().content).decode("utf-8")
        self.assertIn(f'href="{guide.rsplit("/", 1)[-1]}#page=2"', page2)
        self.assertIn("chlorine bleach", page2)
        from libzim.search import Query, Searcher
        found = list(Searcher(zim).search(Query().set_query("chlorine")).get_results(0, 10))
        self.assertIn(f"{guide}.p2.html", found, "a word on page 2 finds page 2")
        self.assertNotIn(f"{guide}.p1.html", found)

    OWN = "Page one tells how to boil water for one full minute before drinking it safely at home."
    SCANNED = "A scanned page on a rocket stove built from clay and sawdust for a small kitchen at home."

    def write_ocr(self, sha):
        """catalog/ocr/T2-001.json next to the test catalog: page 2 read by
        machine (page 1 has text of its own, which must win)."""
        (self.catalog.parent / "ocr").mkdir(exist_ok=True)
        (self.catalog.parent / "ocr" / "T2-001.json").write_text(json.dumps(
            {"id": "T2-001", "read": "2026-12-03", "engine": "test", "check": "test",
             "files": {A: {"sha256": sha, "pages": {"1": "Machine text that must not replace page one's own words.",
                                                     "2": self.SCANNED},
                           "left_out": {}, "scores": {}}}}), encoding="utf-8")

    def test_scanned_pages_are_searchable_by_their_machine_read_text(self):
        """B2: a page with no text of its own is indexed with the text kept in
        catalog/ocr, and says it was read by machine."""
        body = self.stage_pdf([self.OWN, ""])
        self.write_ocr(hashlib.sha256(body).hexdigest())
        zim = self.build()
        guide = A[len("arc/"):]
        entry = zim.get_entry_by_path(f"{guide}.p2.html")
        self.assertTrue(entry.title.endswith(arczim.MACHINE), entry.title)
        page2 = bytes(entry.get_item().content).decode("utf-8")
        self.assertIn("Text read by machine", page2)
        self.assertIn("rocket stove", page2)
        page1 = bytes(zim.get_entry_by_path(f"{guide}.p1.html").get_item().content).decode("utf-8")
        self.assertIn("boil water", page1)
        self.assertNotIn("Text read by machine", page1)
        self.assertNotIn("Machine text", page1, "a page's own text wins")
        from libzim.search import Query, Searcher
        found = list(Searcher(zim).search(Query().set_query("sawdust")).get_results(0, 10))
        self.assertIn(f"{guide}.p2.html", found)

    def test_a_changed_scan_loses_its_machine_read_text(self):
        """The text is pinned to the file's sha-256: a changed file is built
        without it, and the build says so."""
        self.stage_pdf([self.OWN, ""])
        self.write_ocr("0" * 64)
        self.add_zims()
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertIn("changed since their scanned pages were read by machine", out)
        from libzim.reader import Archive
        zim = Archive(str(self.drive / ARC_ZIM))
        self.assertFalse(zim.has_entry_by_path(f"{A[len('arc/'):]}.p2.html"))

    def test_reader_shows_collections_under_the_arc_bar(self):
        """Step 3: a collection's pages open in site/read.html, under the arc's
        bar, with the way back to the page they came from; guides do not."""
        import re
        zim = self.build()
        page = bytes(zim.get_entry_by_path("site/read.html").get_item().content).decode("utf-8")
        self.assertEqual(page.count("<script"), 2, "the colours switch and the page's own")
        self.assertEqual(page.count("<script>"), 2, "inline only (rule 4)")
        for bad in ("src=", "https:", "http:", "@import"):
            self.assertNotIn(bad, page)
        self.assertIn('<iframe id="page"', page)
        self.assertIn('action="search.html"', page, "the bar has the search box")
        data = json.loads(page.split("var ARC_READ = ", 1)[1].split(";\n(function", 1)[0])
        self.assertEqual(data["arc"], arczim.BOOK)
        self.assertEqual(data["home"], "../index.html")
        self.assertEqual(data["books"].get("medicine_en_all_2026-01"), "Medicine wiki")
        self.assertIn("topic-H2.html", data["titles"], "the way back names the topic")
        # Every reader link in the served pages names a collection, never a guide.
        for path in ("index.html", "site/topic-H2.html", "site/topic-S2.html", "site/shelf-community.html"):
            html = bytes(zim.get_entry_by_path(path).get_item().content).decode("utf-8")
            for book in re.findall(r'read\.html(?:\?from=[^"#]*)?#([^"/]+)', html):
                self.assertIn(book, data["books"], path)
            self.assertNotRegex(html, r'read\.html[^"]*\.pdf', path)
        # On the drive's own pages, a collection opens in the library's reader.
        file_topic = (self.drive / "arc/site/topic-H2.html").read_text(encoding="utf-8")
        self.assertIn(f'href="{frontdoor.LIBRARY}/content/{arczim.BOOK}/site/read.html?from=topic-H2.html'
                      '#medicine_en_all_2026-01"', file_topic)

    def test_served_search_page_searches_everything(self):
        """Step 4: every served search box opens the arc's own search page,
        which asks the library about each collection (community answers in
        their own group); one inline script, nothing loaded from elsewhere."""
        import re
        zim = self.build()
        home = bytes(zim.get_entry_by_path("index.html").get_item().content).decode("utf-8")
        self.assertIn('action="site/search.html" method="get" role="search"><input type="search" name="q"', home)
        self.assertNotIn('action="/search"', home)
        topic = bytes(zim.get_entry_by_path("site/topic-S2.html").get_item().content).decode("utf-8")
        self.assertIn('action="search.html"', topic)
        self.assertIn('href="search.html?q=', topic, "a topic's search words open the search page")
        page = bytes(zim.get_entry_by_path("site/search.html").get_item().content).decode("utf-8")
        self.assertEqual(page.count("<script"), 2, "the colours switch and the page's own")
        self.assertEqual(page.count("<script>"), 2, "inline only (rule 4)")
        for bad in ("src=", "https:", "http:", "@import"):
            self.assertNotIn(bad, page)
        data = json.loads(page.split("var ARC_SEARCH = ", 1)[1].split(";\n(function", 1)[0])
        self.assertEqual(data["arc"], arczim.BOOK)
        groups = {b["b"]: b["g"] for b in data["books"]}
        self.assertEqual(groups.get("diy.stackexchange.com_en_all_2026-01"), "com")
        self.assertIn(groups.get("medicine_en_all_2026-01"), ("gui", "enc", "lib"))
        self.assertIn("Drinking water and sanitation", {e["t"] for e in data["index"]},
                      "names and descriptions: what the Kiwix app can still search")
        self.assertTrue(any(k.endswith(".pdf.html") for k in data["where"]), "guides say where they belong")
        for k in data["where"]:
            target = k[:-len(".html")] if k.endswith(".pdf.html") else k
            self.assertTrue(zim.has_entry_by_path(target), k)
        # On the drive's own pages, a topic's search words open the same page in the library.
        file_topic = (self.drive / "arc/site/topic-S2.html").read_text(encoding="utf-8")
        self.assertIn(f'href="{frontdoor.LIBRARY}/content/{arczim.BOOK}/site/search.html?q=', file_topic)
        lib_home = (self.drive / "arc/system/library-home.html").read_text(encoding="utf-8")
        self.assertIn(f'var ARC_BOOK = "{arczim.BOOK}"', lib_home)
        self.assertIn("/site/search.html?q=", lib_home, "the library home sends searches to the arc's page")
        self.assertTrue(re.search(r'<form class="search" action="/search"', lib_home), "Kiwix's own page: fallback")

    def test_colours_switch_on_served_pages_only(self):
        """Owner, 9 Dec 2026: the reader chooses Auto, Day or Night. Served
        pages apply the choice before they are drawn and carry the switch; the
        drive's own pages (no script, rule 4) follow the device, as before."""
        zim = self.build()
        auto_dark = "@media (prefers-color-scheme: dark) { :root:not([data-theme=light]) {"
        for path in ("index.html", "site/topic-S2.html", "site/search.html", "site/read.html"):
            page = bytes(zim.get_entry_by_path(path).get_item().content).decode("utf-8")
            head = page.split("</head>", 1)[0]
            self.assertEqual(head.count(frontdoor.THEME_SCRIPT), 1, path)
            self.assertIn(":root[data-theme=dark] {", page, path)
            self.assertIn(auto_dark, page, path)
        topic = bytes(zim.get_entry_by_path("site/topic-S2.html").get_item().content).decode("utf-8")
        self.assertEqual(topic.count(frontdoor.THEME_SWITCH), 1)
        for button in ('data-t="auto"', 'data-t="light"', 'data-t="dark"'):
            self.assertIn(button, frontdoor.THEME_SWITCH)
        self.assertIn(" hidden>", frontdoor.THEME_SWITCH.split("<button", 1)[0], "hidden until the script runs")
        for rel in (HTML, "arc/site/topic-S2.html", SEARCH):
            text = (self.drive / rel).read_text(encoding="utf-8")
            self.assertNotIn("arc-theme", text, rel)
            self.assertNotIn('class="theme"', text, rel)
            self.assertIn(auto_dark, text, rel)

    def test_if_nothing_opens_never_switches_by_itself(self):
        zim = self.build()
        page = (self.drive / HTML).read_text(encoding="utf-8")
        self.assertNotIn("<script", page, "no switch to the library: one window only (25 Nov 2026)")
        self.assertIn(f'<a href="{frontdoor.LIBRARY}/content/{arczim.BOOK}/index.html">Go to the library</a>', page)
        self.assertEqual(page.count("http:"), page.count(f'href="{frontdoor.LIBRARY}/'),
                         "the only absolute address: the library on this computer")
        for rel in ("arc/site/how.html", "arc/site/topic-S2.html"):
            self.assertNotIn("#stay", (self.drive / rel).read_text(encoding="utf-8"), rel)
        topic = (self.drive / "arc/site/topic-S2.html").read_text(encoding="utf-8")
        self.assertIn('<a href="../../2%20If%20nothing%20opens.html">Home</a>', topic)
        served = bytes(zim.get_entry_by_path("index.html").get_item().content).decode("utf-8")
        self.assertNotIn("If nothing opens</h2>", served, "the served home is the library's own home")
        self.assertIn("<title>Home · Knowledge Arc</title>", served)

    def test_page_text_is_searchable(self):
        zim = self.build()
        from libzim.search import Query, Searcher
        results = list(Searcher(zim).search(Query().set_query("Drinking water sanitation")).get_results(0, 20))
        self.assertIn("site/topic-S2.html", results)

    def test_collection_is_fingerprinted_kept_by_prune_and_mirrored(self):
        self.build()
        self.assertIn(ARC_ZIM, self.checksums(self.drive))
        site = sorted(p.name for p in (self.drive / "arc/site").iterdir() if p.suffix != ".html")
        self.assertEqual([n for n in site if not (n.startswith(arczim.PART_PREFIX) and n.endswith(".zim"))],
                         [arczim.FILE_NAME], "no index files left behind by libzim")
        self.assertTrue([n for n in site if n.startswith(arczim.PART_PREFIX)])
        for name in site:
            self.assertIn(f"arc/site/{name}", self.checksums(self.drive))
        code, out = self.assemble("--prune")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.drive / ARC_ZIM).is_file())
        code, out = quiet(mirror.main, ["--master", str(self.drive), "--copy", str(self.copy)])
        self.assertEqual(code, 0, out)
        self.assertTrue((self.copy / ARC_ZIM).is_file())

    def test_library_home_opens_the_collection_and_launchers_find_it(self):
        self.build()
        page = (self.drive / "arc/system/library-home.html").read_text(encoding="utf-8")
        self.assertIn(f'var ARC_BOOK = "{arczim.BOOK}"', page)
        self.assertIn(f'value="{arczim.BOOK}"', page)
        self.assertIn(b"arc\\site", (self.drive / BAT).read_bytes())
        self.assertIn(b"for d in site collections", (self.drive / SH).read_bytes())
        self.assertIn(b"foreach ($d in @('arc\\site', 'arc\\collections'))", (self.drive / PS1).read_bytes())
        how = (self.drive / "arc/site/how.html").read_text(encoding="utf-8")
        self.assertNotIn(arczim.FILE_NAME, how, "no Android line without the app")

    def test_a_collection_that_cannot_be_read_back_is_deleted(self):
        """libzim on Windows writes a broken header past 2 GiB yet says "ready"
        (3 Dec 2026): the same header, broken by hand, must be caught."""
        self.build()
        bad = self.drive / "broken.zim"
        shutil.copyfile(self.drive / ARC_ZIM, bad)
        with open(bad, "r+b") as f:   # urlPtrPos, as libzim leaves it past 2 GiB on Windows
            f.seek(32)
            f.write(b"\xff" * 8)
        with self.assertRaisesRegex(RuntimeError, "cannot be read back"):
            arczim.readable(bad)
        self.assertFalse(bad.exists())
        arczim.readable(self.drive / ARC_ZIM)   # a good one passes

    def test_an_unreadable_collection_is_a_problem_and_never_lands(self):
        self.add_zims()
        real = arczim.readable

        def broken(path):
            raise RuntimeError("the collection just written cannot be read back: test")
        arczim.readable = broken
        try:
            code, out = self.assemble()
        finally:
            arczim.readable = real
        self.assertNotEqual(code, 0, out)
        self.assertIn("cannot be read back", out)
        self.assertFalse((self.drive / ARC_ZIM).exists())
        self.assertEqual(list((self.drive / "arc/site").glob("*.part*")), [], "no half-built file left")


class PocketKitTest(Fixture):
    """A core drive carries the pocket kit (arc/pocket): "Make a pocket copy"
    makes, with no Python, the same pocket drive a pocket build makes."""
    MINI = "arc/collections/wiki_en_all_mini_2026-01.zim"   # pocket only: core replaces it
    FULL = "arc/collections/wiki_en_all_maxi_2026-01.zim"
    POCKET_PDF = "arc/guides/home/p_pocket_2026.pdf"

    ZIP = LibraryServerTest.ZIP

    def setUp(self):
        super().setUp()
        add_server(self)
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        tags = dict(shelf="encyclopedias", audience="all", job="primary", topic="U4")
        extra = [(self.MINI, "T3-901", "pocket", "zim", "", b"ZIM\x04 short wiki"),
                 (self.FULL, "T3-902", "core", "zim", "REPLACES T3-901 (the short one)", b"ZIM\x04 full wiki"),
                 (self.POCKET_PDF, "T2-903", "pocket", "pdf", "", b"%PDF-1.4 pocket guide\n" * 40)]
        with open(self.catalog, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            for rel, rid, bundle, fmt, notes, body in extra:
                p = self.staging / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(body)
                state[rel] = {"size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns,
                              "sha256": hashlib.sha256(body).hexdigest()}
                w.writerow(row(id=rid, title=rid, publisher="ok", folder=rel, format=fmt, tier="3",
                               bundle=bundle, reviewer="owner", notes=notes, **tags))
        state_path.write_text(json.dumps(state), encoding="utf-8")
        # The library server and the fixture's signed guide are in every edition.
        rows = list(csv.DictReader(io.StringIO(self.catalog.read_text(encoding="utf-8"))))
        for r in rows:
            if r["id"] in ("T9-001", "T2-001"):
                r["bundle"] = "pocket"
        with open(self.catalog, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    def build(self, drive, bundle):
        return quiet(assemble.main, ["--staging", str(self.staging), "--drive", str(drive), "--bundle", bundle,
                                     "--catalog", str(self.catalog), "--publishers", str(self.publishers),
                                     "--frontdoor", str(self.fd)])

    def files(self, root):
        return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in root.rglob("*") if p.is_file()}

    def assert_pocket_drive(self, copy, reference):
        """copy holds exactly the files of a direct pocket build (reference):
        the same paths, the same content except build dates, every file
        matching its CHECKSUMS line, and every link of every page resolving."""
        got, want = self.files(copy), self.files(reference)
        self.assertEqual(sorted(got), sorted(want))
        dated = (HTML, TXT, "arc/system/VERSION.txt", assemble.CHECKSUMS)
        for rel in want:
            if not rel.startswith("arc/site/") and rel not in dated:
                self.assertEqual(got[rel], want[rel], rel)
        sums = self.checksums(copy)
        self.assertEqual(sorted(sums), sorted(set(got) - {assemble.CHECKSUMS}))
        for rel, sha in sums.items():
            self.assertEqual(got[rel], sha, rel)
        for rel in frontdoor.pages(copy):
            for target in frontdoor.links_in((copy / rel).read_text(encoding="utf-8"), rel):
                self.assertTrue((copy / target).is_file(), f"broken link {target} in {rel}")
        self.assertIn("Pocket", (copy / HTML).read_text(encoding="utf-8"))
        self.assertIn("a pocket copy made from a core drive",
                      (copy / "arc/system/VERSION.txt").read_text(encoding="utf-8"))

    def test_core_drive_carries_the_kit_and_the_copy_scripts(self):
        code, out = self.build(self.drive, "core")
        self.assertEqual(code, 0, out)
        kit = self.drive / cl.KIT
        self.assertTrue((kit / self.MINI).is_file(), "the short Wikipedia lives in the kit")
        self.assertFalse((self.drive / self.MINI).exists(), "never where the drive's library would serve it")
        self.assertTrue((self.drive / self.FULL).is_file())
        for rel in (HTML, TXT, "arc/site/keep.html", "arc/system/CATALOG.csv", "arc/system/VERSION.txt",
                    "arc/system/library-home.html", "arc/system/CHECKSUMS.sha256"):
            self.assertTrue((kit / rel).is_file(), rel)
        self.assertNotIn(self.FULL, (kit / "arc/system/CATALOG.csv").read_text(encoding="utf-8"))
        self.assertNotIn(self.MINI, (self.drive / "arc/system/CATALOG.csv").read_text(encoding="utf-8"))
        for dest in assemble.POCKET_COPY_DEST.values():
            self.assertTrue((self.drive / dest).is_file(), dest)
        self.assertEqual((self.drive / cl.POCKET_COPY_WINDOWS).read_bytes().count(b"\n"),
                         (self.drive / cl.POCKET_COPY_WINDOWS).read_bytes().count(b"\r\n"))
        keep = (self.drive / "arc/site/keep.html").read_text(encoding="utf-8")
        self.assertIn("Make a pocket copy", keep)
        self.assertNotIn("Make a pocket copy", (kit / "arc/site/keep.html").read_text(encoding="utf-8"))
        big = self.checksums(self.drive)
        self.assertIn(f"{cl.KIT}/{self.MINI}", big, "the kit is checked and mirrored with the drive")
        self.assertIn(assemble.KIT_CHECKSUMS, big)
        pocket = self.checksums(kit)
        self.assertIn(self.MINI, pocket)
        self.assertNotIn(self.FULL, pocket)
        self.assertFalse([r for r in pocket if r.startswith(cl.KIT) or "pocket copy" in r], "no kit in a pocket")

    @unittest.skipUnless(arczim.available()[0], "libzim and pypdf not installed (requirements-build.txt)")
    def test_the_kit_opens_the_pocket_parts_of_the_drive(self):
        """The kit's own collection holds no PDF: it forwards to the drive's
        pocket parts, which the pocket copy's list carries; the bigger
        edition's parts stay behind."""
        code, out = self.build(self.drive, "core")
        self.assertEqual(code, 0, out)
        from libzim.reader import Archive
        site = self.drive / "arc/site"
        kit_zim = Archive(str(self.drive / cl.KIT / ARC_ZIM))
        books = assert_every_pdf_reaches_its_part(self, kit_zim, site)
        self.assertEqual(books, {arczim.PART_PREFIX + "home"})
        self.assertEqual(forwards_to(kit_zim, self.POCKET_PDF[len("arc/"):])[0],
                         arczim.PART_PREFIX + "home")
        self.assertTrue((site / f"{arczim.PART_PREFIX}home-more.zim").is_file(), "core's own guides")
        pocket = self.checksums(self.drive / cl.KIT)
        self.assertIn(f"arc/site/{arczim.PART_PREFIX}home.zim", pocket)
        self.assertNotIn(f"arc/site/{arczim.PART_PREFIX}home-more.zim", pocket)
        self.assertFalse([e for e in zim_entries(kit_zim)
                          if not e.is_redirect and e.get_item().mimetype == "application/pdf"])

    def test_pocket_build_has_no_kit(self):
        code, out = self.build(self.drive, "pocket")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.drive / cl.KIT).exists())
        self.assertFalse((self.drive / cl.POCKET_COPY_WINDOWS).exists())
        self.assertTrue((self.drive / self.MINI).is_file())

    def test_one_drive_build_keeps_the_kit_in_place_on_a_second_run(self):
        """make-arc's default: downloaded straight onto the drive, the kit's own
        rows into the kit (download.py). Two runs: nothing copied twice, no
        stray files, no second Wikipedia where the library would serve it."""
        one = Path(self.tmp.name) / "one"
        state = json.loads((self.staging / ".download-state.json").read_text(encoding="utf-8"))
        main, kit_state = {}, {}
        for rel, entry in state.items():
            dest = one / (f"{cl.KIT}/{rel}" if rel == self.MINI else rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((self.staging / rel).read_bytes())
            e = dict(entry, mtime_ns=dest.stat().st_mtime_ns)
            (kit_state if rel == self.MINI else main)[rel] = e
        (one / ".download-state.json").write_text(json.dumps(main), encoding="utf-8")
        (one / cl.KIT / ".download-state.json").write_text(json.dumps(kit_state), encoding="utf-8")
        for run in (1, 2):
            code, out = quiet(assemble.main, ["--staging", str(one), "--drive", str(one), "--bundle", "core",
                                              "--catalog", str(self.catalog), "--publishers", str(self.publishers),
                                              "--frontdoor", str(self.fd)])
            self.assertEqual(code, 0, f"run {run}: {out}")
            self.assertNotIn("copied", out, f"run {run}: everything is already in place")
            self.assertFalse((one / self.MINI).exists())
            self.assertNotIn(f"{cl.KIT}/.download-state.json", self.checksums(one))

    def run_script(self, cmd):
        import subprocess
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return out.returncode, out.stdout + out.stderr

    def test_make_a_pocket_copy_windows_and_sh(self):
        import shutil
        import subprocess
        code, out = self.build(self.drive, "core")
        self.assertEqual(code, 0, out)
        reference = Path(self.tmp.name) / "pocket-built"
        code, out = self.build(reference, "pocket")
        self.assertEqual(code, 0, out)
        ran = 0
        ps = shutil.which("powershell")
        if ps:
            copy = Path(self.tmp.name) / "pocket-ps"
            code, out = self.run_script([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                         str(self.drive / assemble.SYSTEM / "make-pocket-copy.ps1"),
                                         "-Target", str(copy), "-Yes"])
            self.assertEqual(code, 0, out)
            self.assertIn("ALL GOOD", out)
            self.assert_pocket_drive(copy, reference)
            code, out = self.run_script([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                         str(self.drive / assemble.SYSTEM / "make-pocket-copy.ps1"),
                                         "-Target", str(copy), "-Yes"])
            self.assertEqual(code, 0, out)
            self.assertIn("Copy 0 files", out, "a second run copies nothing")
            code, out = self.run_script([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                         str(self.drive / assemble.SYSTEM / "make-pocket-copy.ps1"),
                                         "-Target", str(self.drive / "inside"), "-Yes"])
            self.assertEqual(code, 1, out)
            self.assertIn("That is this drive", out)
            ran += 1
        sh = shutil.which("sh")
        if sh and subprocess.run([sh, "-c", "command -v shasum || command -v sha256sum"],
                                 capture_output=True).returncode == 0:
            copy = Path(self.tmp.name) / "pocket-sh"
            code, out = self.run_script([sh, (self.drive / assemble.SYSTEM / "make-pocket-copy.sh").as_posix(),
                                         copy.as_posix(), "--yes"])
            self.assertEqual(code, 0, out)
            self.assertIn("ALL GOOD", out)
            self.assert_pocket_drive(copy, reference)
            ran += 1
        if not ran:
            self.skipTest("needs PowerShell or sh")

    def test_a_mirrored_copy_can_make_a_pocket_copy_too(self):
        import shutil
        ps = shutil.which("powershell")
        if not ps:
            self.skipTest("needs PowerShell")
        self.assertEqual(self.build(self.drive, "core")[0], 0)
        code, out = quiet(mirror.main, ["--master", str(self.drive), "--copy", str(self.copy)])
        self.assertEqual(code, 0, out)
        self.assertTrue((self.copy / cl.KIT / self.MINI).is_file(), "the kit is mirrored")
        reference = Path(self.tmp.name) / "pocket-built"
        self.assertEqual(self.build(reference, "pocket")[0], 0)
        pocket = Path(self.tmp.name) / "pocket-from-mirror"
        code, out = self.run_script([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                     str(self.copy / assemble.SYSTEM / "make-pocket-copy.ps1"),
                                     "-Target", str(pocket), "-Yes"])
        self.assertEqual(code, 0, out)
        self.assert_pocket_drive(pocket, reference)


class WithoutCollectionPackagesTest(Fixture):
    def test_build_works_and_says_the_collection_was_skipped(self):
        real = arczim.available
        arczim.available = lambda: (False, "libzim is not installed: skipped")
        try:
            code, out = self.assemble()
        finally:
            arczim.available = real
        self.assertEqual(code, 0, out)
        self.assertIn("NOTE: libzim is not installed", out)
        self.assertFalse((self.drive / ARC_ZIM).exists())
        self.assertTrue((self.drive / HTML).is_file())


if __name__ == "__main__":
    unittest.main()


class HeldOpenTest(unittest.TestCase):
    """make-arc stops before clearing arc/site when the library still runs
    from the drive (a rebuild on 9 Dec 2026 failed halfway: Windows refused
    to delete the served collection after other pages were gone)."""

    @unittest.skipUnless(os.name == "nt", "Windows refuses to rename a file held open")
    def test_a_collection_held_open_is_reported_and_nothing_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            site.mkdir()
            (site / "a.zim").write_bytes(b"x")
            (site / "b.zim").write_bytes(b"y")
            with open(site / "a.zim", "rb"):
                self.assertEqual([p.name for p in frontdoor.held_open(site)], ["a.zim"])
            self.assertEqual(sorted(p.name for p in site.iterdir()), ["a.zim", "b.zim"])
            self.assertEqual(frontdoor.held_open(site), [])


class LlamaUnpackTest(unittest.TestCase):
    """llama.cpp's engine (search by meaning): each archive unpacks where the
    launchers look, llama-server beside its libraries; links become copies."""

    def test_each_llama_archive_unpacks_where_the_launchers_look(self):
        t = assemble.unpack_target
        for name, folder in (("llama-b12977-bin-win-cpu-x64.zip", "arc/software/windows/llama"),
                             ("llama-b12977-bin-macos-arm64.tar.gz", "arc/software/mac/llama-arm64"),
                             ("llama-b12977-bin-macos-x64.tar.gz", "arc/software/mac/llama-x64"),
                             ("llama-b12977-bin-ubuntu-x64.tar.gz", "arc/software/linux/llama"),
                             ("llama-b13500-bin-ubuntu-x64.tar.gz", "arc/software/linux/llama")):   # a later release
            self.assertEqual(t(f"arc/software/x/{name}"), (folder, "flat"), name)
        self.assertIsNone(t("arc/software/windows/llama-b12977-bin-win-cuda-12.4-x64.zip"), "not a build the arc carries")

    def test_links_become_copies_and_links_to_nothing_are_skipped(self):
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "llama-b1-bin-ubuntu-x64.tar.gz"
            with tarfile.open(src, "w:gz") as t:
                def add(name, data=None, link=None):
                    info = tarfile.TarInfo(f"llama-b1/{name}")
                    if link:
                        info.type, info.linkname = tarfile.SYMTYPE, link
                        t.addfile(info)
                    else:
                        info.size = len(data)
                        t.addfile(info, io.BytesIO(data))
                add("llama-server", b"\x7fELF server")
                add("libllama.so.1.1.1", b"\x7fELF library")
                add("libllama.so.1", link="libllama.so.1.1.1")
                add("libllama.so", link="libllama.so.1")   # a link to a link
                add("libgone.so", link="libnothing.so")
                add("libevil.so", link="../../../outside")
            out = Path(tmp) / "unpacked"
            assemble.unpack(src, out, "flat")
            self.assertEqual((out / "libllama.so").read_bytes(), b"\x7fELF library")
            self.assertEqual((out / "libllama.so.1").read_bytes(), b"\x7fELF library")
            self.assertFalse((out / "libllama.so").is_symlink())
            self.assertEqual(sorted(p.name for p in out.iterdir()),
                             ["libllama.so", "libllama.so.1", "libllama.so.1.1.1", "llama-server"])

    def test_a_pocket_copy_never_carries_search_by_meaning(self):
        entries = {"arc/software/ai/embedding-model_x.gguf": "1", "arc/software/ai/www/index.html": "2",
                   "arc/software/windows/llama-b1-bin-win-cpu-x64.zip": "3",
                   "arc/software/windows/llama/llama-server.exe": "4", "arc/software/mac/llama-arm64/libllama.dylib": "5",
                   "arc/software/windows/kiwix/kiwix-serve.exe": "6",
                   "arc/start-search-by-meaning.sh": "7", "arc/Start search by meaning (Mac).command": "8"}
        self.assertEqual(assemble.pocket_entries(entries, {}), {"arc/software/windows/kiwix/kiwix-serve.exe": "6"})


@unittest.skipUnless(np, "numpy not installed (requirements-build.txt)")
class SearchByMeaningTest(Fixture):
    """A core drive with search by meaning: the engine unpacked, the meaning
    pack placed for the drive's guides, only with the model it was made with."""
    LLAMA = "arc/software/windows/llama-b1-bin-win-cpu-x64.zip"
    MODEL = "arc/software/ai/embedding-model_test.gguf"
    PACK = "arc/software/ai/meaning-pack_test.zip"
    ZIP = LibraryServerTest.ZIP

    def setUp(self):
        super().setUp()
        add_server(self)
        import zipfile
        import meaning_index as mi
        self.mi = mi
        files = {}
        p = self.staging / self.LLAMA
        p.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("llama-server.exe", b"MZ fake engine")
            z.writestr("llama.dll", b"MZ fake library")
        files[self.LLAMA] = p
        p = self.staging / self.MODEL
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"GGUF fake model")
        files[self.MODEL] = p
        self.write_pack(hashlib.sha256(b"GGUF fake model").hexdigest())
        files[self.PACK] = self.staging / self.PACK
        self.stage(files)
        with open(self.catalog, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            for rid, rel, fmt in (("T9-014", self.LLAMA, "zip"), ("T9-018", self.MODEL, "gguf"),
                                  ("T9-020", self.PACK, "zip")):
                w.writerow(row(id=rid, title=rid, publisher="ok", folder=rel, format=fmt, tier="9",
                               bundle="core", reviewer="pending-owner", shelf="software", audience="all"))

    def write_pack(self, model_sha):
        mi = self.mi
        v = mi.to_int8(np.random.default_rng(1).normal(size=(3, mi.DIMS)))
        blocks = [{"sha256": self.sha[A], "path": A, "passages": 2},
                  {"sha256": "c" * 64, "path": "arc/guides/home/gone.pdf", "passages": 1}]
        lines = [{"path": A, "page": n, "item": "T2-001", "text": f"boil {n}"} for n in (1, 2)] + \
                [{"path": "arc/guides/home/gone.pdf", "page": 1, "item": "T2-009", "text": "gone"}]
        info = {"format": mi.FORMAT, "model": "embedding-model_test.gguf", "model_sha256": model_sha,
                "dims": mi.DIMS, "words": mi.WORDS, "step": mi.STEP, "made": "2026-12-09", "blocks": blocks}
        (self.staging / self.PACK).parent.mkdir(parents=True, exist_ok=True)
        mi.write_pack(self.staging / self.PACK, info, v, lines)

    def stage(self, files):
        state_path = self.staging / ".download-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        for rel, p in files.items():
            state[rel] = {"size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns,
                          "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        state_path.write_text(json.dumps(state), encoding="utf-8")

    def test_engine_unpacked_and_index_placed_for_the_drives_guides(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.drive / "arc/software/windows/llama/llama-server.exe").read_bytes(), b"MZ fake engine")
        info = json.loads((self.drive / self.mi.INDEX / "info.json").read_text(encoding="utf-8"))
        self.assertEqual(info["passages"], 2, "only the blocks of guides on this drive")
        sums = self.checksums(self.drive)
        self.assertIn(f"{self.mi.WWW}/index.html", sums, "the page and its index are fingerprinted")
        self.assertIn(f"{self.mi.INDEX}/vectors.i8", sums)

    def test_rule_4_the_helper_page_is_the_one_narrow_exception(self):
        """Rule 4: the search-by-meaning page (served by its engine, 8643) may
        hold inline scripts and call the library (8642) and the embedding
        engine (8644); no other page names the engine, and nothing loads
        from anywhere else."""
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        page = (self.drive / self.mi.WWW / "index.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("<script"), 2, "the colours switch and the search")
        self.assertEqual(page.count("<script>"), 2, "inline only")
        for bad in ("src=", "https:", "@import", "url(", "<link"):
            self.assertNotIn(bad, page)
        self.assertEqual(page.count("http:"), page.count("http://127.0.0.1:8642") + page.count("http://127.0.0.1:8644"))
        self.assertIn("http://127.0.0.1:8644", page)
        for rel in frontdoor.pages(self.drive):
            text = (self.drive / rel).read_text(encoding="utf-8")
            self.assertNotIn("8644", text, rel)
            self.assertNotIn("8643", text, f"{rel}: only the served search page links to the meaning page")
        www = [p.relative_to(self.drive).as_posix() for p in (self.drive / self.mi.WWW).rglob("*.html")]
        self.assertEqual(www, [f"{self.mi.WWW}/index.html"], "the exception is this one page")

    def test_mac_and_linux_launchers_only_where_search_by_meaning_is_set_up(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        sums = self.checksums(self.drive)
        for dest in assemble.MEANING_DEST.values():
            self.assertTrue((self.drive / dest).is_file(), dest)
            self.assertIn(dest, sums, "fingerprinted like the other launchers")
            self.assertNotIn(b"\r\n", (self.drive / dest).read_bytes(), "shell scripts keep LF")
        sh = (self.drive / "arc/start-search-by-meaning.sh").read_text(encoding="ascii")
        for switch in ("--host 127.0.0.1", "--port \"$RERANK_PORT\" --cors-origins localhost",
                       '--no-ui --port "$EMBED_PORT" --cors-origins "http://127.0.0.1:$RERANK_PORT"',
                       "software/mac/llama-arm64/llama-server", "software/mac/llama-x64/llama-server",
                       "software/linux/llama/llama-server"):
            self.assertIn(switch, sh)
        self.assertNotIn("--no-ui --host 127.0.0.1 --path", sh, "--no-ui would turn --path off")
        self.assertFalse(any(rel in assemble.MEANING_DEST.values() for rel in assemble.pocket_entries(sums, {})),
                         "a pocket copy never offers search by meaning")
        # A pack that cannot be placed: the launchers go too.
        self.write_pack("9" * 64)
        self.stage({self.PACK: self.staging / self.PACK})
        code, out = self.assemble()
        self.assertEqual(code, 1, out)
        for dest in assemble.MEANING_DEST.values():
            self.assertFalse((self.drive / dest).exists(), dest)

    @unittest.skipUnless(arczim.available()[0], "libzim and pypdf not installed (requirements-build.txt)")
    def test_the_served_search_page_links_to_search_by_meaning(self):
        """Rule 4: the served search page may link (a plain link, no call) to
        the meaning page on 127.0.0.1:8643, only on a drive that has it."""
        from libzim.reader import Archive
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        page = bytes(Archive(str(self.drive / ARC_ZIM)).get_entry_by_path("site/search.html")
                     .get_item().content).decode("utf-8")
        self.assertIn(f'<a id="meaning-link" href="{frontdoor.MEANING}/">', page)
        self.assertEqual(page.count("http:"), page.count("http://127.0.0.1:8643/"), "no other address")
        self.assertIn("Start search by meaning", page)
        # A pocket copy's pages never link to it: the kit's pages are built from the
        # pocket rows, and the pack is a core row (test_catalog: helper rows are core).

    def test_a_pack_made_with_another_model_is_refused_and_nothing_placed(self):
        code, out = self.assemble()
        self.assertEqual(code, 0, out)
        self.write_pack("9" * 64)
        self.stage({self.PACK: self.staging / self.PACK})
        code, out = self.assemble()
        self.assertEqual(code, 1, out)
        self.assertIn("T9-020: search by meaning was not set up", out)
        self.assertIn("another embedding model", out)
        self.assertFalse((self.drive / self.mi.WWW).exists(), "no index or page of an earlier pack is left")
        self.assertFalse(any(rel.startswith(self.mi.WWW) for rel in self.checksums(self.drive)))

    def test_no_embedding_model_on_the_drive_is_refused(self):
        with open(self.catalog, encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["id"] != "T9-018"]
        with open(self.catalog, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        code, out = self.assemble()
        self.assertEqual(code, 1, out)
        self.assertIn("no embedding model", out)
        self.assertFalse((self.drive / self.mi.WWW).exists())

    def test_a_pack_that_cannot_be_read_is_a_problem_not_a_crash(self):
        (self.staging / self.PACK).write_bytes(b"PK\x03\x04 not really a zip")
        self.stage({self.PACK: self.staging / self.PACK})
        code, out = self.assemble()
        self.assertEqual(code, 1, out)
        self.assertIn("T9-020: search by meaning was not set up", out)
        self.assertTrue((self.drive / A).exists(), "the rest of the drive is built")

    def test_no_helper_leaves_it_all_out(self):
        code, out = self.assemble("--no-helper")
        self.assertEqual(code, 0, out)
        for rel in (self.LLAMA, self.MODEL, self.PACK, "arc/software/windows/llama", self.mi.WWW):
            self.assertFalse((self.drive / rel).exists(), rel)
        self.assertTrue((self.drive / "arc/software/windows/kiwix/kiwix-serve.exe").exists())
