"""make-arc.py, the one command that makes an arc: drive checks, space, and
that it downloads straight onto the drive unless --archive is given. The
download and build themselves are covered by test_download and test_build.

Run: python -m unittest discover -s tests
"""

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_arc", REPO / "make-arc.py")
make_arc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_arc)
sys.path.insert(0, str(REPO / "scripts"))
import assemble  # noqa: E402
import download  # noqa: E402
import preflight  # noqa: E402


class MakeArcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.calls = []
        self.saved = (download.main, assemble.main, make_arc.file_system, preflight.probe, preflight.keep_awake)
        download.main = lambda argv: self.calls.append(("download", argv)) or 0
        assemble.main = lambda argv: self.calls.append(("assemble", argv)) or 0
        preflight.probe = lambda row: None                 # no network in tests
        preflight.keep_awake = lambda: (preflight.OK, "kept awake")

    def tearDown(self):
        (download.main, assemble.main, make_arc.file_system, preflight.probe,
         preflight.keep_awake) = self.saved
        self.tmp.cleanup()

    def run_main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = make_arc.main(["--no-search", "--yes", "--edition", "pocket", *argv])
        return code, out.getvalue()

    def test_downloads_straight_onto_the_drive(self):
        drive = self.root / "drive"
        code, out = self.run_main("--drive", str(drive))
        self.assertEqual(code, 0, out)
        (_, dl), (_, asm) = self.calls
        self.assertEqual(dl[dl.index("--dest") + 1], str(drive.resolve()))
        self.assertEqual(asm[asm.index("--staging") + 1], asm[asm.index("--drive") + 1])
        self.assertEqual(dl[dl.index("--bundle") + 1], "pocket")
        self.assertIn('Double-click "1 Open Knowledge Arc"', out)
        self.assertIn("Checks before the download", out)
        self.assertIn("kept awake", out)   # the stub's sentence, in the checks

    def test_check_downloads_nothing(self):
        code, out = self.run_main("--drive", str(self.root / "drive"), "--check")
        self.assertEqual((code, self.calls), (0, []), out)
        self.assertIn("Ready", out)

    def test_check_says_not_ready_without_internet(self):
        preflight.probe = lambda row: "no answer (getaddrinfo failed)"
        code, out = self.run_main("--drive", str(self.root / "drive"), "--check")
        self.assertEqual((code, self.calls), (1, []), out)
        self.assertIn("No website answered", out)
        self.assertIn("Not ready", out)

    def test_archive_keeps_downloads_apart(self):
        drive, archive = self.root / "drive", self.root / "archive"
        self.run_main("--drive", str(drive), "--archive", str(archive))
        (_, dl), (_, asm) = self.calls
        self.assertEqual(dl[dl.index("--dest") + 1], str(archive.resolve()))
        self.assertEqual(asm[asm.index("--drive") + 1], str(drive.resolve()))

    def test_fat32_is_refused_with_how_to_fix(self):
        make_arc.file_system = lambda path: "FAT32"
        with self.assertRaises(SystemExit) as e:
            self.run_main("--drive", str(self.root / "stick"))
        self.assertIn("exFAT", str(e.exception))
        self.assertEqual(self.calls, [])

    def test_never_inside_the_repository(self):
        with self.assertRaises(SystemExit):
            self.run_main("--drive", str(REPO / "build-here"))
        self.assertEqual(self.calls, [])

    def test_space_on_one_drive_counts_what_is_already_there(self):
        rows = [{"folder": "arc/collections/a.zim", "size_bytes": str(10 ** 9), "format": "zim", "shelf": "x"}]
        drive = self.root / "drive"
        before = make_arc.space_needed(rows, drive, drive)[drive]
        (drive / "arc/collections").mkdir(parents=True)
        with open(drive / "arc/collections/a.zim", "wb") as f:
            f.truncate(10 ** 9)   # sparse: already downloaded
        after = make_arc.space_needed(rows, drive, drive)[drive]
        self.assertEqual(before - after, 10 ** 9)
        self.assertEqual(after, make_arc.EXTRA)


# The pocket fitting pass at the end of the content review (owner, 23 Nov 2026).
FIT_PASS_PENDING = False


class PocketBudgetTest(unittest.TestCase):
    def test_the_pocket_edition_fits_a_32_gb_stick(self):
        """A "32 GB" stick holds about 31 GB once formatted exFAT. Keep the
        pocket edition (with the arc's own collection and the programs) under
        29 GB on the drive (owner, 23 Nov 2026; was 28), so no catalog change quietly overflows it."""
        import catalog_lib as cl
        rows = make_arc.drive_rows(cl.read_csv(cl.CATALOG)[1], "pocket")
        size = make_arc.needed_on_drive(rows)
        if FIT_PASS_PENDING and size >= 29e9:
            # Owner, 23 Nov 2026: during the content review, gather everything
            # first and cut pocket to fit at the end. Until that pass, an
            # overflow is reported, not a failure. Set FIT_PASS_PENDING to
            # False when the fitting pass is done.
            self.skipTest(f"pocket is {size / 1e9:.1f} GB on the drive, over 29 GB: fitting pass pending")
        self.assertLess(size, 29e9)


class EditionSizesInTheDocsTest(unittest.TestCase):
    """The edition sizes people read come from one place: make-arc.py's
    estimate of what each edition needs on the drive (needed_on_drive). Each
    text that states a size must stay within 1 GB of it, so a catalog change
    that moves an edition shows up here, not in a stranger's full drive."""

    # (file, pattern, editions its numbers stand for, in order)
    PLACES = [
        ("README.md", r"\*\*Pocket\*\* \| about (\d+) GB", ["pocket"]),
        ("README.md", r"\*\*Core\*\* \| about (\d+) GB", ["core"]),
        ("README.md", r"\*\*Standard\*\* \| about (\d+) GB", ["standard"]),
        ("README.md", r"\*\*Full\*\* \| about (\d+) GB", ["full"]),
        ("docs/architecture.md", r"\| \*\*pocket\*\* \| ~(\d+) GB", ["pocket"]),
        ("docs/architecture.md", r"\| \*\*core\*\* \| ~(\d+) GB", ["core"]),
        ("docs/architecture.md", r"\| \*\*standard\*\* \| ~(\d+) GB", ["standard"]),
        ("docs/architecture.md", r"\| \*\*full\*\* \| ~(\d+) GB", ["full"]),
        ("catalog/README.md", r"about ([\d.]+) GB on the drive; limit", ["pocket"]),
        ("catalog/README.md", r"so about (\d+), (\d+) and (\d+) GB on the drive", ["core", "standard", "full"]),
        ("scripts/drive/MAINTENANCE.txt", r"the pocket edition, about (\d+) GB", ["pocket"]),
        ("scripts/frontdoor.py", r'"core": \("Core edition", "about (\d+) GB', ["core"]),
        ("scripts/frontdoor.py", r'"standard": \("Standard edition", "about (\d+) GB', ["standard"]),
        ("scripts/frontdoor.py", r'"full": \("Full edition", "about (\d+) GB', ["full"]),
        ("scripts/frontdoor.py", r"smallest edition \(about (\d+) GB", ["pocket"]),
    ]

    def test_every_stated_size_follows_make_arc(self):
        import re
        import catalog_lib as cl
        rows = cl.read_csv(cl.CATALOG)[1]
        need = {e: make_arc.needed_on_drive(make_arc.drive_rows(rows, e)) / 1e9 for e in cl.BUNDLES}
        for name, pattern, editions in self.PLACES:
            text = (REPO / name).read_text(encoding="utf-8")
            found = re.findall(pattern, text)
            self.assertEqual(len(found), 1, f"{name}: expected one match for {pattern!r}")
            stated = found[0] if isinstance(found[0], tuple) else (found[0],)
            for edition, value in zip(editions, stated):
                with self.subTest(file=name, edition=edition):
                    self.assertLessEqual(abs(float(value) - need[edition]), 1.0,
                                         f"{name} says {value} GB for {edition}; make-arc.py estimates "
                                         f"{need[edition]:.1f} GB: update the text")


class BuildPackagesTest(unittest.TestCase):
    """Python older than 3.11 can't install libzim: make-arc says what the
    arc will lack and asks, instead of quietly building a lesser arc."""

    def setUp(self):
        self.saved = (make_arc.FULL_PYTHON, make_arc.has_build_packages, make_arc.ask)
        make_arc.FULL_PYTHON = (99, 0)          # this Python counts as too old
        make_arc.has_build_packages = lambda: False

    def tearDown(self):
        make_arc.FULL_PYTHON, make_arc.has_build_packages, make_arc.ask = self.saved

    def ensure(self, *argv, answer="n"):
        self.asked = []
        make_arc.ask = lambda question, default="": self.asked.append(question) or answer
        args = make_arc.argparse.Namespace(no_search=False, yes="--yes" in argv)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            make_arc.ensure_build_packages(args)
        return out.getvalue()

    def test_too_old_python_explains_and_stops_unless_agreed(self):
        with self.assertRaises(SystemExit):
            self.ensure()
        out = self.ensure(answer="y")
        self.assertIn("need Python 99.0 or newer", out)
        self.assertIn("not searchable", out)
        self.assertIn("python.org", out)

    def test_yes_goes_on_without_asking(self):
        self.assertIn("not searchable", self.ensure("--yes"))
        self.assertEqual(self.asked, [])

    def test_portable_python_gets_the_packages_itself(self):
        """On the portable Python (marked by get-python), pip installs into it:
        no .venv-build, which can't be made on an exFAT drive on a Mac or Linux."""
        runs = []
        saved = (make_arc.is_portable, make_arc.subprocess.run)
        make_arc.is_portable = lambda: True
        make_arc.subprocess.run = lambda cmd, **kw: runs.append(cmd)
        state = iter([False, True])          # missing first, there after pip
        make_arc.has_build_packages = lambda: next(state)
        try:
            out = self.ensure()
        finally:
            make_arc.is_portable, make_arc.subprocess.run = saved
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0][:4], [sys.executable, "-m", "pip", "install"])
        self.assertFalse([c for c in runs if c[1:3] == ["-m", "venv"]])   # no .venv-build made
        self.assertNotIn("not searchable", out)
        self.assertEqual(self.asked, [])


class PortablePythonTest(unittest.TestCase):
    """make-arc.bat / .command fetch a pinned portable Python when the computer
    has none new enough (scripts/portable-python.txt, get-python.ps1 / .sh)."""

    TRIPLES = {"windows-x86_64": "x86_64-pc-windows-msvc", "mac-arm64": "aarch64-apple-darwin",
               "mac-x86_64": "x86_64-apple-darwin", "linux-x86_64": "x86_64-unknown-linux-gnu",
               "linux-aarch64": "aarch64-unknown-linux-gnu"}

    def setUp(self):
        self.pins, self.fields = {}, {}
        for line in (REPO / "scripts" / "portable-python.txt").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if not parts or line.startswith("#"):
                continue
            if len(parts) == 2:
                self.fields[parts[0]] = parts[1]
            else:
                self.pins[parts[0]] = parts[1:]

    def test_one_pinned_file_per_computer(self):
        self.assertRegex(self.fields["release"], r"^\d{8}$")
        self.assertRegex(self.fields["version"], r"^3\.(1[1-9])\.\d+$")   # libzim needs 3.11+
        self.assertEqual(set(self.pins), set(self.TRIPLES))
        for key, (sha, name) in self.pins.items():
            self.assertRegex(sha, r"^[0-9a-f]{64}$", key)
            self.assertEqual(name, f"cpython-{self.fields['version']}+{self.fields['release']}-"
                                   f"{self.TRIPLES[key]}-install_only_stripped.tar.gz", key)

    def test_launchers_use_it(self):
        bat = (REPO / "make-arc.bat").read_text(encoding="utf-8")
        command = (REPO / "make-arc.command").read_text(encoding="utf-8")
        # Mac/Linux: get-python.sh alone knows the cache folder; the launcher
        # asks it for the path. Windows: make-arc.bat builds the path itself
        # (a user name outside the console's code page would not survive
        # PowerShell's output), so it must match get-python.ps1's layout.
        self.assertIn("scripts/get-python.sh --installed", command)
        self.assertNotIn("portable-python.txt", command)
        self.assertIn(r"scripts\get-python.ps1", bat)
        self.assertIn(r'findstr /b /c:"version " scripts\portable-python.txt', bat)
        self.assertIn(r"%LOCALAPPDATA%\knowledge-arc\python-%PYVER%\python.exe", bat)
        ps1 = (REPO / "scripts" / "get-python.ps1").read_text(encoding="utf-8")
        for part in ("Join-Path $env:LOCALAPPDATA 'knowledge-arc'", 'Join-Path $base "python-$version"',
                     "Join-Path $target 'python.exe'"):
            self.assertIn(part, ps1)
        self.assertIn("exit /b %CODE%", bat)   # make-arc.py's exit code, for --check in scripts
        # A recipe copied from a Windows checkout has CRLF in the pin file: the
        # sh side reads it through one function that strips it (a plain bracket
        # list, which every awk knows), and git keeps the file LF.
        sh = (REPO / "scripts" / "get-python.sh").read_text(encoding="utf-8")
        awks = [line for line in sh.splitlines() if "awk " in line]
        self.assertEqual(len(awks), 1)
        self.assertIn("{sub(/[^0-9A-Za-z._+-]+$/,\"\")}", awks[0])
        self.assertNotIn("\r", sh)
        self.assertIn("scripts/portable-python.txt text eol=lf",
                      (REPO / ".gitattributes").read_text(encoding="utf-8"))
        for script in ("get-python.ps1", "get-python.sh"):
            text = (REPO / "scripts" / script).read_text(encoding="utf-8")
            self.assertIn("portable-python.txt", text)
            self.assertIn(make_arc.PORTABLE_MARK, text)
            self.assertTrue(text.isascii(), script)   # Windows PowerShell 5.1 reads BOM-less files as ANSI

    def test_scripts_parse(self):
        import shutil
        import subprocess
        sh = shutil.which("sh")
        if sh:
            for f in ("make-arc.command", "scripts/get-python.sh"):
                r = subprocess.run([sh, "-n", str(REPO / f)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"{f}: {r.stderr}")
        ps = shutil.which("powershell")
        if ps:
            for f in ("scripts/get-python.ps1", "launchers/open-knowledge-arc.ps1", "launchers/make-pocket-copy.ps1"):
                path = str(REPO / f).replace("'", "''")
                r = subprocess.run([ps, "-NoProfile", "-Command",
                                    f"$e = $null; [void][System.Management.Automation.Language.Parser]::"
                                    f"ParseFile('{path}', [ref]$null, [ref]$e); $e.Count"],
                                   capture_output=True, text=True)
                self.assertEqual(r.stdout.strip(), "0", f"{f}: {r.stdout}{r.stderr}")
        if not (sh or ps):
            self.skipTest("neither sh nor PowerShell here")

    def test_ps1_reports_an_installed_python(self):
        """get-python.ps1 -Installed prints the path of a Python already in the
        cache folder (and only that), and prints nothing when there is none."""
        import os
        import shutil
        import subprocess
        ps = shutil.which("powershell")
        if not ps or os.name != "nt":
            self.skipTest("Windows PowerShell only")
        with tempfile.TemporaryDirectory() as tmp:
            run = lambda: subprocess.run(   # noqa: E731
                [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 str(REPO / "scripts" / "get-python.ps1"), "-Installed"],
                capture_output=True, text=True, env=dict(os.environ, LOCALAPPDATA=tmp))
            r = run()
            self.assertEqual((r.returncode, r.stdout), (1, ""))
            python = Path(tmp) / "knowledge-arc" / f"python-{self.fields['version']}" / "python.exe"
            python.parent.mkdir(parents=True)
            python.write_bytes(b"")
            r = run()
            self.assertEqual((r.returncode, r.stdout.strip()), (0, str(python)))


class PreflightTest(unittest.TestCase):
    """scripts/preflight.py: which sources are asked, how failures are read
    and reported. No network: download's fetchers are replaced."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = (download.open_url, download.fetch_text, preflight.probe)

    def tearDown(self):
        download.open_url, download.fetch_text, preflight.probe = self.saved
        self.tmp.cleanup()

    @staticmethod
    def row(rid, url, folder=None, fmt="pdf", size=""):
        return {"id": rid, "source_url": url, "folder": folder or f"arc/guides/x/{rid}.pdf",
                "format": fmt, "size_bytes": size}

    def answer(self, body=b"%PDF-1.7", error=None):
        def open_url(url, start=0, end=None, timeout=None):
            if error:
                raise error
            return contextlib.closing(io.BytesIO(body))
        download.open_url = open_url

    def test_skips_what_is_already_there_or_hosted(self):
        hosted = next(p for p in (REPO / "hosted").rglob("*.pdf"))
        rows = [self.row("A", "https://a.org/a.pdf"),
                self.row("B", "https://b.org/b.pdf", size="3"),
                self.row("H", "https://h.org/h.pdf", folder=hosted.relative_to(REPO / "hosted").as_posix())]
        there = self.root / rows[1]["folder"]
        there.parent.mkdir(parents=True)
        there.write_bytes(b"abc")
        self.assertEqual([r["id"] for r in preflight.to_fetch(rows, self.root)], ["A"])

    def test_a_pinned_list_kept_in_hosted_is_not_asked(self):
        """T2-311 (the DELF samples): every pinned file is in hosted/, so the
        website (which puts a bot check in front of them) is never asked."""
        cl = download.cl
        row = next(r for r in cl.read_csv(cl.CATALOG)[1] if r["id"] == "T2-311")
        self.assertTrue(preflight.hosted(row))
        self.assertEqual(preflight.to_fetch([row], self.root), [])
        self.answer(error=AssertionError("the website was asked"))
        self.assertIsNone(preflight.probe(row))

    def test_quick_asks_one_item_per_site_thorough_asks_all(self):
        rows = [self.row(f"A{i}", f"https://a.org/{i}.pdf") for i in range(3)] + \
               [self.row("B", "https://b.org/b.pdf")]
        asked = []

        def probe(r):
            asked.append(r["id"])
            return "refuses downloads by script (HTTP 403)" if r["id"].startswith("A") else None
        preflight.probe = probe
        failed, sites, todo = preflight.check_sources(rows, self.root)
        self.assertEqual((sorted(asked), sites, todo), (["A0", "B"], 2, 4))
        self.assertEqual(len(failed["a.org"]), 3)          # the whole site counts
        lines = preflight.source_lines(failed, sites, todo, False)
        self.assertEqual(lines[0][0], preflight.WARNING)
        self.assertIn("a.org: refuses downloads by script", lines[1][1])
        asked.clear()
        failed, _, _ = preflight.check_sources(rows, self.root, thorough=True)
        self.assertEqual(sorted(asked), ["A0", "A1", "A2", "B"])
        self.assertEqual(len(failed["a.org"]), 3)

    def test_kiwix_down_blocks(self):
        rows = [self.row("Z", "https://download.kiwix.org/zim/x/y_2026-01.zim.meta4", fmt="zim"),
                self.row("P", "https://p.org/p.pdf")]
        preflight.probe = lambda r: "no answer (timed out)" if r["id"] == "Z" else None
        failed, sites, todo = preflight.check_sources(rows, self.root)
        levels = [level for level, _ in preflight.source_lines(failed, sites, todo, False)]
        self.assertIn(preflight.PROBLEM, levels)
        self.assertFalse(preflight.report([(preflight.PROBLEM, "x")], lambda s: None))
        self.assertTrue(preflight.report([(preflight.WARNING, "x")], lambda s: None))

    def test_probe_reads_answers_like_the_download(self):
        import urllib.error
        r = self.row("P", "https://p.org/p.pdf")
        self.answer()
        self.assertIsNone(preflight.probe(r))
        self.answer(b"<!DOCTYPE html><html>")
        self.assertIn("web page", preflight.probe(r))
        self.answer(error=urllib.error.HTTPError(r["source_url"], 403, "Forbidden", {}, None))
        self.assertIn("HTTP 403", preflight.probe(r))
        self.answer(error=urllib.error.HTTPError(r["source_url"], 429, "Too many", {}, None))
        self.assertIsNone(preflight.probe(r))                 # download.py waits and retries
        self.answer(error=urllib.error.URLError("getaddrinfo failed"))
        self.assertIn("no answer", preflight.probe(r))
        import http.client
        self.answer(error=http.client.IncompleteRead(b""))   # not an OSError: must not crash the checks
        self.assertIn("no answer", preflight.probe(r))

    def test_an_item_failure_stays_with_the_item(self):
        """Quick mode: a site that doesn't answer counts for all its items; one
        item that is gone (404, an out-of-date count) counts for itself only,
        and doesn't make Kiwix look down."""
        rows = [self.row("Z1", "https://download.kiwix.org/zim/a/a_2026-01.zim.meta4", fmt="zim"),
                self.row("Z2", "https://download.kiwix.org/zim/b/b_2026-01.zim.meta4", fmt="zim"),
                self.row("P", "https://p.org/p.pdf")]
        preflight.probe = lambda r: preflight.why(
            urllib.error.HTTPError(r["source_url"], 404, "gone", {}, None)) if r["id"] == "Z1" else None
        failed, sites, todo = preflight.check_sources(rows, self.root)
        self.assertEqual([r["id"] for r, _ in failed["download.kiwix.org"]], ["Z1"])
        levels = [level for level, _ in preflight.source_lines(failed, sites, todo, False)]
        self.assertNotIn(preflight.PROBLEM, levels)
        preflight.probe = lambda r: preflight.why(urllib.error.HTTPError(r["source_url"], 404, "", {}, None))
        failed, sites, todo = preflight.check_sources(rows, self.root)
        self.assertNotIn("No website answered", " ".join(t for _, t in preflight.source_lines(
            failed, sites, todo, False)))

    def test_file_list_count_is_checked(self):
        r = self.row("T2-158", "https://x.org/", fmt="pdf (999 files)", folder="arc/guides/health/x")
        self.assertIn("lists", preflight.probe(r))

    def test_a_newer_kiwix_version_counts_as_fetched(self):
        """download.py saves a newer collection in place of a pinned one that was
        gone, at another size; its state file records it."""
        r = self.row("Z", "https://download.kiwix.org/zim/a/a_2026-01.zim.meta4", fmt="zim",
                     folder="arc/collections/a_2026-01.zim", size="999")
        target = self.root / r["folder"]
        target.parent.mkdir(parents=True)
        target.write_bytes(b"newer")
        self.assertFalse(preflight.fetched(r, self.root))
        download.State(self.root).put(self.root, target, "0" * 64)
        self.assertTrue(preflight.fetched(r, self.root))

    def test_writable(self):
        self.assertIsNone(preflight.writable(self.root))
        blocker = self.root / "file"
        blocker.write_text("x")
        self.assertIsNotNone(preflight.writable(blocker / "sub"))



class SearchByMeaningOptionsTest(MakeArcTest):
    """--no-helper reaches the download and the build; --meaning-pack puts a
    pack already on this computer where the download checks it."""
    test_downloads_straight_onto_the_drive = test_check_downloads_nothing = None
    test_check_says_not_ready_without_internet = test_archive_keeps_downloads_apart = None
    test_fat32_is_refused_with_how_to_fix = test_never_inside_the_repository = None
    test_space_on_one_drive_counts_what_is_already_there = None

    def test_no_helper_is_passed_on_and_shrinks_the_estimate(self):
        import catalog_lib as cl
        code, out = self.run_main("--drive", str(self.root / "drive"), "--edition", "core", "--no-helper")
        (_, dl), (_, asm) = self.calls
        self.assertIn("--no-helper", dl)
        self.assertIn("--no-helper", asm)
        rows = cl.read_csv(cl.CATALOG)[1]
        core = make_arc.drive_rows(rows, "core")
        self.assertTrue(any(cl.is_helper(r) for r in core))
        without = make_arc.drive_rows([r for r in rows if not cl.is_helper(r)], "core")
        files = sum(int(r["size_bytes"] or 0) for r in core if cl.is_helper(r))
        self.assertGreater(make_arc.needed_on_drive(core) - make_arc.needed_on_drive(without), files,
                           "its files, plus the engines unpacked and the index placed")
        self.run_main("--drive", str(self.root / "drive"), "--edition", "core")
        self.assertNotIn("--no-helper", self.calls[-1][1])

    def test_meaning_pack_is_copied_where_the_download_checks_it(self):
        import catalog_lib as cl
        pack_row = next(r for r in cl.read_csv(cl.CATALOG)[1] if r["folder"].startswith(assemble.MEANING_PACK))
        mine = self.root / "my-pack.zip"
        mine.write_bytes(b"PK\x03\x04 a pack")
        drive = self.root / "drive"
        code, out = self.run_main("--drive", str(drive), "--edition", "core", "--meaning-pack", str(mine))
        self.assertEqual((drive / pack_row["folder"]).read_bytes(), b"PK\x03\x04 a pack")
        self.assertEqual(self.calls[0][0], "download", "copied before the download, which checks it")

    def test_asked_with_the_edition_when_the_edition_is_asked(self):
        import catalog_lib as cl
        rows = cl.read_csv(cl.CATALOG)[1]
        saved, asked = make_arc.ask, []
        try:
            def args(*argv):
                ns = make_arc.argparse.Namespace(no_helper=False, meaning_pack=None, edition=None, yes=False)
                for a in argv:
                    setattr(ns, a, True)
                return ns
            for answer, kept in (("", True), ("y", True), ("n", False), ("No", False)):
                make_arc.ask = lambda q, d="", a=answer: asked.append(q) or a or d
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(make_arc.choose_helper(args(), rows, "core"), kept, answer)
                self.assertIn("8 GB of memory", out.getvalue())
            self.assertEqual(len(asked), 4)
            for given, kept in (("edition", True), ("yes", True), ("meaning_pack", True), ("no_helper", False)):
                self.assertEqual(make_arc.choose_helper(args(given), rows, "core"), kept, given)
            self.assertFalse(make_arc.choose_helper(args(), rows, "pocket"), "pocket has none")
            self.assertEqual(len(asked), 4, "asked only when the edition was asked")
        finally:
            make_arc.ask = saved

    def test_saying_no_leaves_it_out_of_download_and_build(self):
        saved = (make_arc.ask, make_arc.choose_edition)
        make_arc.ask = lambda q, d="": "n" if "Add it?" in q else "y"
        make_arc.choose_edition = lambda args, all_rows, drive, staging: ("core", True)   # as if asked
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                make_arc.main(["--no-search", "--drive", str(self.root / "drive")])
        finally:
            make_arc.ask, make_arc.choose_edition = saved
        (_, dl), (_, asm) = self.calls
        self.assertIn("--no-helper", dl)
        self.assertIn("--no-helper", asm)

    def test_meaning_pack_and_no_helper_do_not_go_together(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main("--drive", str(self.root / "drive"), "--no-helper", "--meaning-pack", "x.zip")


if __name__ == "__main__":
    unittest.main()
