# Knowledge Arc — Architecture (v0.3)

*Status: vision reset agreed with the owner on 21 Nov 2026 (sections 1-4, 7, 10). Navigation tags (phase 2) and the drive layout (phase 3) are built; the website (phase 4), the pocket edition (phase 5) and the card and keep-alive instructions (phase 6) followed the same day; the README's Status section says what is still to come. Section 12 records the launcher prototype, first tested on the v0.2 layout and re-run on the new one. Section 13 records the AI helper agreed on 25 Nov 2026 and designed on 7 Dec 2026 (not built; full design in `docs/ai-helper.md`).*

---

## 1. Design principles

1. **The drive is the product.** Everything needed to read the content lives on the drive, including the software. Nothing assumes an internet connection or a pre-installed app.
2. **It explains itself.** A stranger who finds a copy years from now, with none of us there, can tell what it is, use it, keep it alive and pass it on.
3. **A learning library, not a crisis tool.** People browse subjects and learn. Emergencies and first aid are a topic like any other.
4. **Degrade gracefully.** With the library engine running: one website, one search over the indexed collections. With no program at all: the website's pages and every start-here guide still open in a plain browser.
5. **Open formats only.** ZIM, PDF, HTML, plain text, images, MP4. No databases, no containers, no proprietary formats as the only copy of anything.
6. **Trusted sources only.** Every item comes from an approved publisher or has been individually reviewed, and every item is recorded in the catalog with its origin.
7. **Built to grow.** A stable top level of subjects; new topics, items, shelves and editions slot in without a redesign. Pages are generated from the catalog.
8. **AI-ready, not AI-dependent.** Real text and clean metadata, so a future local AI can index it; nothing requires AI.

---

## 2. What the arc is, and how someone uses it

**An offline website on a drive.** Plain files underneath (PDF, ZIM), a small portable engine on the drive (the Kiwix library server, which runs without installing), a website on top.

### The journey of someone who holds a copy

1. **They open the drive.** The top level shows four things only (section 3). A sticker on the drive says "Offline library: double-click 1 Open Knowledge Arc".
2. **They double-click `1 Open Knowledge Arc`** for their computer (Windows or Mac; D19, 25 Nov 2026). On Windows a small "Knowledge Arc" window appears at once ("Opening the library..."), the library engine starts hidden, and **one** browser opens on the library. The window has two buttons, "Open the library again" and "Close the library"; closing it stops the engine. No console window stays open.
3. **If nothing opens,** they double-click `2 If nothing opens.html`. It opens in the browser on any computer, with no program and no script: a short panel says what to try (the launcher again, a plain link to the library, the Kiwix reader, Android, reading the guides), then the usual home. Every topic page works, and every start-here guide (PDF) opens.
4. **The library runs: one website**, the same subjects and topics, plus the big collections (Wikipedia, medicine, iFixit, CD3WD, Gutenberg, courses, maps), and **one search** over every collection that has a search index. Collections built without one (iFixit, LibreTexts, Khan Academy, all-Gutenberg, maps; section 12) are marked "open to browse". Closing the small window stops it and leaves nothing on the computer.
5. **On an Android phone:** plug in the drive (USB-C, or an adapter), open guides from the Files app, install the Kiwix app from `arc/software/android/` to open the collections. The arc's own collection shows the same subjects.
6. **Passing it on:** copy the whole drive to another exFAT drive, or make a pocket copy (section 7). The maintenance guide explains how, for a stranger.

**The drive carries its own programs** (phase 4d, owner 21 Nov 2026), so nothing on the computer has to work except the operating system: `1 Open Knowledge Arc` opens the library in the drive's own Firefox ESR (`arc/software/windows/firefox/`, Mozilla's Mac disk image, or the Linux build), in a fresh temporary profile with `arc/software/firefox-user.js` (no first-run pages or update attempts), and falls back to the computer's browser. The How to use page lists, for whatever is on the drive, what to open when something fails: the drive's Firefox, SumatraPDF (Windows) or MuPDF (Android) for the guides, and the Kiwix desktop reader (Windows, Mac, Linux), which opens the collections with no browser and no server. Windows Firefox is unpacked from Mozilla's installer with its `/ExtractDir` switch, so that step needs a Windows build machine. Tested on Windows 21 Nov 2026: the launcher started the drive's Firefox, which showed the arc's home.

**iPhones** are not designed for: they can open the PDF guides from the Files app, nothing more. **Sharing over Wi-Fi** from a laptop (so phones nearby read in their browser) is a secondary, advanced option: it raises the Windows firewall question, so it has its own launcher and lives in the advanced instructions.

### Users, devices and power

- **Users:** anyone, from technical to non-technical, adults, teens and children (children with an adult or through the "For children" door).
- **Devices:** Windows and Mac laptops, Android phones and tablets. Linux possible.
- **Power:** may be limited. The arc must stay usable from a charged Android phone (the pocket arc is sized for that).

---

## 3. Drive layout (built since phase 3, 21 Nov 2026)

```
/  (drive root)
├── 1 Open Knowledge Arc (Windows).bat ← starts the library from the drive and opens it in the browser
├── 1 Open Knowledge Arc (Mac).command
├── 2 If nothing opens.html            ← the website with no program (opens in any browser, no script)
└── arc/
    ├── START-HERE.txt                 ← plain-text twin, for a computer without a browser
    ├── open-knowledge-arc.sh          ← Linux (--share: over Wi-Fi)
    ├── Share over Wi-Fi (Windows).bat ← advanced: phones nearby read the library in a browser
    ├── Share over Wi-Fi (Mac).command
    ├── Make a pocket copy (Windows).bat ← above pocket: makes a pocket copy on a stick, offline
    ├── Make a pocket copy (Mac).command
    ├── pocket/                        ← above pocket: the pocket kit, laid out like a pocket drive
    ├── site/                          ← the website's other pages (subjects, topics, shelves, doors)
    ├── guides/<subject>/              ← PDFs: start-here guides and other books, one folder per subject
    ├── collections/                   ← ZIMs: encyclopedias, courses, videos, maps, the arc's own collection
    ├── software/                      ← windows/, mac/, linux/ (Kiwix server), android/ (Kiwix app)
    └── system/                        ← CATALOG.csv, CHECKSUMS.sha256, VERSION.txt, verify.bat/.sh,
                                         MAINTENANCE.txt, library-home.html, open-knowledge-arc.ps1 (the
                                         Windows small window), recipe/ (the build recipe);
                                         site/ also holds card.html, the card to print, and paper.html, what to print
```

Rules:
- **Only four things at the top.** Everything a stranger shouldn't have to understand lives in `arc/`. The names start with 1 and 2 because Windows Explorer and the Mac Finder sort by name: the launcher comes first, the fallback page second, `arc/` last. A rebuild removes the entry files of earlier builds (`1 START-HERE.html`, `2 Open full library (...)`, `arc/open-full-library.sh`; `assemble.RETIRED`) if they name the arc, so the old way in never sits next to the new one.
- **Catalog paths are drive paths.** Each catalog row's `folder` starts with `arc/` (`arc/guides/<home subject>/`, `arc/collections/`, `arc/software/<os>/`); the lint checks it against the row's tags. The archive (staging) uses the same paths.
- **The recipe travels with the arc.** `arc/system/recipe/` holds the files git tracks (catalog, scripts, docs, tests), so anyone holding a copy can refresh or rebuild it.
- **Start-here guides exist as PDF or HTML,** even if they are also inside a ZIM (CONTRIBUTING.md rule 3). Topics whose start-here is a collection (Wikipedia, Gutenberg, courses) are exempt.
- **Plain, descriptive English file names** (`poultry-slaughter-smallholder_hsa_2016.pdf`), no special characters, folder names that read as words.

The v0.2 layout (`00_EMERGENCY/`, `01_LIVING/`, `02_KNOWLEDGE/`, `90_SOFTWARE/`, `99_SYSTEM/` at the root, by tier) was replaced in phase 3.

---

## 4. The website and its navigation

### Research basis (21 Nov 2026)

- **Separate topic and format schemes** (Rosenfeld & Morville, *Information Architecture*): grouping by subject suits browsing, grouping by format or A-Z suits finding a known thing. Mixing both in one list confuses ("which aisle has the marshmallows?"), so they are two separate menus.
- **Flat beats deep** (Nielsen Norman Group): every extra level loses people; top labels must be distinct and not overlap; add shortcuts (A-Z, most used) and breadcrumbs. Kolibri keeps topic trees 2-4 levels deep.
- **Independent facets** (Europeana's "Theme" and "Type of media" filters; the Internet Archive's media types plus collections, an item in several collections). Faceted navigation tests well in digital libraries when the tags are consistent and people are tested regularly (Blumer, Hügi & Schneider 2014).
- **A stable top covering all knowledge** (Britannica's *Outline of Knowledge*, 10 parts read as a circle; Dewey's 10 classes): new things go in underneath, the top doesn't change.
- **Plain labels on top, precise codes underneath** (public libraries moving from Dewey to bookstore-style BISAC categories browse better, Dewey stays more precise at scale; evidence is thin).
- **What comparable offline projects do:** Internet-in-a-Box and Kiwix show a flat list of packages, with no subject layer.

### The scheme (agreed 21 Nov 2026)

**Subjects** (main menu; stable; plain labels) → **topics** (the areas in `catalog/coverage.csv`; the table below shows the first ones, `coverage.csv` has them all) → **items**. Big topics are split into **sections** (a 4th level, owner 21 Nov 2026): Animals has Poultry, Small animals, Sheep and goats, Pigs, Cattle, Bees, Animal health; each section has its own "start here" items. The owner expects more depth over time, so new levels go in as sections first.

| Subject | Topics today (coverage ids) | Room for later |
|---|---|---|
| Health & medicine | S1 first aid and emergency care, H1 medicine and diagnosis, H2 medicines, H3 pregnancy, birth and children's health, H4 dental, mental health, disability, H5 nutrition and fitness (renamed 30 Nov 2026) | |
| Food & farming | F1 growing food, F2 animals and livestock, F3 cooking, preserving and storing, F4 wild plants, fungi, hunting and fishing, B6 farming at scale | forestry, fishing |
| Home, water & energy | S2 drinking water and sanitation, S3 shelter and warmth, S4 preparedness, E1 energy off the grid | household skills |
| Making & repairing | R1 repair, R2 building, B1 tools and metalwork, B2 woodworking and crafts, B3 textiles and leather, B4 practical chemistry and materials, B5 electricity and electronics, B7 engineering and machines | vehicles, computers |
| Maps, radio & travel | C1 communication and radio, N1 maps, navigation, weather, time | transport |
| Science, maths & nature | U2 science, U3 mathematics | ecology, astronomy, nature |
| History, society & ideas | U4 history, geography, law and society | philosophy, religion, economics |
| Languages & reference | U1 encyclopedias and reference, U5 languages and dictionaries, U23 keeping knowledge alive: archives, books and records (30 Nov 2026) | other-language editions |
| Learning & teaching | T1 school curriculum, T2 children's reading, T3 teaching others, T7 family life (30 Nov 2026) | |
| Stories & literature | K1 literature and books | poetry, plays, children's stories |
| Arts, music, films & games | K2 arts, music and play | films, sport, games |

**Shelves** (second menu, by format): Guides & manuals · Books · Encyclopedias · Courses · Videos · Films · Music & audio · Maps.

**Doors:** For children (gathers children's items from every subject) · Search everything (full library) · A-Z of topics.

**Home page:** a short "what is this", the subjects, the shelves, the doors, then "Keep it alive and pass it on" (check, copy, pocket copy) and "About this arc" (who made it, when, how sources were chosen, link to the catalog).

**Topic page:** breadcrumbs (Home › Subject › Topic), then:
1. **Start here:** the item(s) whose job is primary, with one line on what they teach.
2. **Go deeper:** the depth items.
3. **In the big library:** deep links and ready-made searches into Wikipedia, CD3WD, Gutenberg and other collections, built from the topic's keywords in `coverage.csv`. They work when the full library runs; without it the page says so.
4. **Related topics.**

**Placement rules:**
- Each item has one home topic and can appear in others (a farming film lives in Food & farming and on the Films shelf).
- Big multi-subject collections (Wikipedia, CD3WD, Gutenberg, Khan Academy) live on their shelf and appear inside each relevant topic as "in the big library" entries.
- Community content (Stack Exchange, WikiCiv, Low-tech Magazine) is always labelled "community answers".
- First aid is a topic under Health. The checked page links of the old emergency list (`frontdoor/situations.csv`) become its "where to look" list; the French emergency numbers (`frontdoor/numbers.csv`) appear there and on the card.

**Tags that drive it** (added 21 Nov 2026): each catalog row has `label` (the name people see, when the title is a code or not unique), `topic` (coverage ids, home first), `section` (one of its home topic's sections, or blank), `shelf` (the format shelves above, plus `community` for labelled community answers and `software`), `audience` (all, children, advanced) and `job` (primary, depth, cross-check, gap-filler, copy), which sets its order: primary items are the topic's "start here". `catalog/subjects.csv` lists the subjects; `coverage.csv` gains a `subject` column. All pages are generated from these by the build.

**Two ways into the same site:**
- **No program** (`file://`): `2 If nothing opens.html` and the pages in `arc/site/`, with links to the PDFs. The fallback since D19 (25 Nov 2026); before, it was the front door (`1 START-HERE.html`, D11).
- **Full library** (built in phase 4b, 21 Nov 2026): the same pages and the guides packed as the arc's own collection, `arc/site/knowledge-arc_en_all.zim` (`scripts/arczim.py`, with libzim and pypdf from `requirements-build.txt` on the build machine only; never needed by users). The launchers serve it with the other collections; the library home page (`/`) opens it, unless the address asks for a search (`?q=`) or the list of collections (`?list`). Each topic can show **"In the encyclopedias"** (step 5, 25 Nov 2026): articles inside the collections that we picked and checked, from `frontdoor/deeplinks.csv` (topic, the collections it can open in, best first, the article's path, a label, when and how it was checked). The build opens each collection on the drive with libzim and keeps only the articles it really holds, using the next collection in the list when the first lacks one (the pocket edition's Wikipedia holds fewer articles), and prints a NOTE for any left out; where it cannot read a collection it keeps the link. Candidates are found and checked in the exact pinned version on Kiwix's online library (browse.library.kiwix.org, through a browser: it refuses scripts), opening each article and reading its start (a disambiguation page or a redirect is replaced by the real article). A collection's pages open in its reader, `site/read.html?from=<page>#<collection>/<path>` (step 3, 25 Nov 2026): the page under the arc's bar (home, the way back to the topic or the search results, the page's title and collection, search, "Open full window"), the address following the page (reload, Back), links to the internet caught with "not available offline", a PDF inside a collection opened full window (Chrome will not show a PDF in a sandboxed frame; the drive's Firefox would). Guides open as before, full window. Every search box in it opens its own search page, `site/search.html` (step 4, 25 Nov 2026, see below); the library home's forms (Kiwix's own results page) are only the fallback when the arc's collection did not load. Each guide also gets a small guide page (`<pdf>.html`) that carries its text in the index and links to the PDF, because Kiwix builds result snippets from the stored item and raw PDF bytes are unreadable. Tested in a visible Chrome on 21 Nov 2026: a search for a word found only inside a guide PDF ("scalding") returns its guide page with a readable snippet, and the PDF opens in Chrome's viewer, also at `#page=N` from a topic page (the PDF responses carry no sandbox policy). The file lives in `arc/site/` (generated, not a catalog item), so it is fingerprinted and mirrored but never pruned; its bytes change on every build. **The PDFs themselves are in part books** next to it (4 Dec 2026), `arc/site/knowledge-arc_en_guides-<subject>[-more][-<n>].zim`, each holding at most 1.8 GB: libzim on Windows cannot write a ZIM over 2 GiB (every position past 2^31 in the header comes out as -1 and no reader opens the file; 4.1.0, 4.0.0 and 3.13.1 alike, found by the first real pocket build on 3 Dec 2026, whose collection was 3.16 GB). A subject's pocket PDFs and its bigger editions' PDFs are in separate parts (`-more`), so the pocket parts are the same on every drive and the pocket kit's collection opens the drive's own instead of packing the PDFs again. In the main book each PDF's path holds a small page that forwards to its part (an inline script keeps `#page=N`; a plain link without it), so every link and search result works unchanged. In the Kiwix app a link from one collection to another may not open, so on a phone the PDFs open from the Files app (as before). The build reads every ZIM it writes back before placing it and lists a broken one as a problem. Without the build packages the build still works and prints a NOTE.

**Search and indexing: what to fix** (owner, 25 Nov 2026: "put the indexing/search feature as a thing to fix"). How it works today: each collection's own full-text index (built by openZIM, not by us); the arc's own collection, whose index holds the site's pages, the HTML books and the text of every guide; and, with no program running, `arc/site/search.html`, which searches names and one-line descriptions only. The gaps, in order:
1. **One search, in the arc's design**: done in step 4 (25 Nov 2026). The served page `site/search.html` (in the arc's own collection, one inline script) shows at once the topics and the names and descriptions that match (all the Kiwix app or reader can do, with a note saying so); then, if the library answers, the guides' full text (a guide opens straight at its PDF), and each collection's results as data (`/search?format=xml`, one request per collection, three at a time so one of the library's four threads stays free for the reader, 20-30 s limit each, "More from …" for the next ten), page titles for collections without a full search (`/suggest`), and community answers in their own labelled box; filters All, Guides, Encyclopedias, Books & courses, Community answers. Extracts keep only Kiwix's bold, built as text. Every served search box, a topic's search words (served, and on the drive's pages when the arc's collection exists) and the library home send searches there. Any words go to the library, Arabic or "C++" too (only the names-and-descriptions matching needs a-z or digits). Tested with the real kiwix-serve 3.8.1 in headless Chrome: real CD3WD, military medicine, USDA and chemistry Wikipedia collections, an unindexed one (page titles), community answers, "More from …", the filters, a collection cut short on purpose (skipped by the library, only its group drops out), and the page opened with no library (names and descriptions plus the note). In the drive's Firefox: the page runs its script and a guide's PDF opens in Firefox's viewer; the full results in Firefox are for the owner's walkthrough. Kiwix 3.8 details the script handles: totals with a thousands separator ("1,256"), error replies that are not valid XML (status 404 = no full search, 400 = not loaded), `/suggest` titles and paths escaped for HTML inside its JSON. Still: a guide's extract starts with its guide page's title and buttons (fix 2 changes the guide pages).
2. **Guides indexed page by page**: done (B1, 25 Nov 2026). `arczim.py` adds, for each page of a guide holding at least 80 characters of text, an entry `<pdf>.p<N>.html` indexed with that page's text only (not a front article; in the Kiwix app it is a small page with "Open the guide at page N"); the guide's own entry keeps only its title and opening, so its name still finds it. The search page lists a guide once, opening at its best page (`<pdf>#page=N`), with "Also on pages …", and the extract is that page's own text. Measured on the 72 real guides this repo hosts: 10,407 page entries, +12 MB (about 1.2 KB a page); about +45 MB for pocket, +80 MB for full. The AI helper needs this too (section 13).
3. **Collections without a full-text index** (iFixit, LibreTexts, Khan Academy, all-Gutenberg, maps) are found only by title (`/suggest`); a title-only match must say so.
4. **Scanned pages**: done (B2, owner 3 Dec 2026: OCR once, check, keep; not at every build). Measured on 764 downloaded PDFs with the build's own extractor: 535 pages without text in 37 files (the xiangqi rules T2-338, the FAO boats T2-384, Toy Joy in T2-423, 31 of the Practical Action briefs in T2-425); the rest were covers and blank pages, and the 19 rows with `text_layer` blank all had text. `scripts/ocr_scans.py` (a maintainer tool, `requirements-ocr.txt`: RapidOCR with the PP-OCRv5 English model, pip-installable, no program to install) reads only the pages with no text of their own, once, and keeps the checked text in `catalog/ocr/<id>.json`, pinned by each file's sha-256. The check: lines read with confidence under 0.75 dropped; a page kept only with at least 80 characters, mean confidence 0.85 and 70% real English words (wordfreq), else left out with the reason recorded (drawings giving only noise); people compared a sample of page pictures with their text (`--review`). Result of the run of 3 Dec 2026: 521 pages kept, 139 left out (mostly wordless picture guides); the check of 98 pages (every 10th kept page per file, the borderline ones, the left-out ones with text) found no garbage kept and no page wrongly left out, only small losses that leave the words searchable (two columns read across on one page, a few lines dropped on a stamped typed letter and under a boxed heading, the numbers of tables out of order). The build (`arczim.py`) needs no OCR program and adds no time: a page with no text of its own takes the kept text, its search entry's title ends "(text read by machine)", its page says so ("it may have mistakes; the PDF shows the real page"), and the search page shows "text read by machine" beside it. The PDF on the drive stays as published. A file whose sha-256 changed is built without its machine-read text and the build prints a NOTE; another NOTE lists guides with no searchable text at all. Found on the way: PDFs encrypted with AES (with an empty password, e.g. the Wood Handbook T2-103) gave no text without the `cryptography` package, now a build package. Choosing OCR at every build was set aside: about 300 MB of OCR packages and up to 30 minutes more for every builder, text differing between computers, nobody checking it.
5. **Ranking across collections** is Kiwix's, per collection; results are grouped by collection rather than mixed.
6. **Search by meaning** (not just matching words): later, with the AI helper (section 13; designed 7 Dec 2026 as a meaning index built by make-arc, `docs/ai-helper.md` section 5).

---

## 5. Formats

| Content type | Format on drive | Why |
|---|---|---|
| Websites / encyclopedias / courses | ZIM (Kiwix) | Compressed, searchable, standard, readable by other tools later |
| Guides, manuals, books | PDF with real text layer | Opens in any browser; searchable; AI-indexable |
| The website | HTML (and the arc's own ZIM) | Zero dependency in the browser; search in the full library |
| Ebooks | PDF preferred; EPUB kept alongside if that's the original | Windows has no built-in EPUB reader |
| Maps | ZIM (Kiwix OpenStreetMap) and/or PDF map sheets | Search + printable fallback |
| Videos, films, music | MP4 / audio files, or ZIM where Kiwix packages a channel or course | Shelves of their own |

Scanned-image PDFs are only accepted when nothing better exists, and are flagged in the catalog (not searchable, not AI-indexable).

---

## 6. Quality gate ("no garbage")

1. **Approved publisher list** (`catalog/publishers.csv`). Institutional and established sources only.
2. **Anything outside the list** needs an individual review, recorded in the catalog with who reviewed it and why it's included.
3. **Every item gets a catalog row** in `catalog/catalog.csv`. Its header is the canonical schema; see `catalog/README.md`. `download_date` and `sha256` are filled by the download script.
4. **Medical content gets a date check.** Prefer the newest edition; note the edition in the file name.
5. **The catalog is the gate** (D14, owner, 21 Nov 2026). Every row of an edition goes on the drive if its publisher is `approved`, `approved-pending-owner` or `item-review-required`; there is no separate sign-off step, so a row added to the catalog joins every arc built after it, including arcs others make with `make-arc.py`. The checks happen before a row is added (verified source, approved publisher, contents read). The first-aid guides (formerly Tier 1, 7 items) are read item by item. Spot checks per collection (D9) are still recorded in `reviewer`, as a record.

---

## 7. Editions and copies

| Edition | Size | Holds | For |
|---|---|---|---|
| **pocket** | ~25 GB (32 GB card or stick; limit 29 GB) | the website, every document (all PDFs, every layer, except a few big books the owner placed in core), the medical encyclopedia, repairs (iFixit, CD3WD), Wikipedia (the 50,000 most important articles in full and the opening of the 1 million most-read, no pictures), Shakespeare (Folger, 42 PDFs), classic literature in translation (Greek and Latin, Slavic, German and Scandinavian, Middle Eastern, Indian and Persian, East Asian; 1.8 GB), Blender Studio's open movies, all the programs | phones, small sticks, passing on |
| **core** | ~261 GB | adds the full Wikipedia with pictures, the France map, Wikibooks, Gutenberg children's books, English literature and French, Italian, Spanish and Portuguese literature in English, OpenStax textbooks (biology, the human body, algebra, statistics, chemistry, astronomy), Crash Course videos, the classic books of government and law, more medical and energy references | the everyday copy |
| **standard** | ~371 GB | adds community answers, Gutenberg subject sets, courses and textbooks, trades textbooks, Practical Action's technical briefs, picture books, Wiktionary | the main copy |
| **full** | ~730 GB | adds all of Gutenberg, Khan Academy, Wikisource, Europe maps | the master and the station |

Each edition includes the one before. Since phase 5 (21 Nov 2026) every document is in every edition, because documents are small (exceptions, decided by the owner one by one so pocket keeps its room: the OpenStax textbooks *Anatomy and Physiology* and *Concepts of Biology*, 22 Nov 2026; *Elementary Algebra*, *Introductory Statistics*, *Chemistry* and *Astronomy*, NIST's *From Sundials to Atomic Clocks* and the EU soil biodiversity atlas, 23 Nov 2026; more from the history, languages and arts reviews, among them a college music theory textbook and Smarthistory's two art history volumes, 24 Nov 2026; all start in core and are listed in the catalog test. Pocket must stay under 29 GB on the drive); the editions differ in their collections. Survive, sustain and rebuild size the collections; they are not the navigation. Each copy says which edition it is (home page and About, with what the bigger editions add).

**Pocket copies from any bigger drive** (owner, 22 Nov 2026; D16). A bigger drive carries the **pocket kit**, `arc/pocket/`, laid out like a pocket drive: the pocket edition's own pages, its search collection, catalog, version log and file list (`arc/pocket/arc/system/CHECKSUMS.sha256`), and the pocket rows the bigger edition replaces (the pocket edition's two Wikipedias, 8 GB; the drive's own library never sees them). `arc/Make a pocket copy` copies each listed file from the kit if it is there, else from the drive, then checks every file on the copy. It needs no internet and no Python (CONTRIBUTING.md rule 10): PowerShell on Windows, `sh` on Mac and Linux; it refuses FAT32 when a file is 4 GB or more, and a stopped copy carries on. Tested 22 Nov 2026 on the whole catalog with placeholder files: the copy made from a core drive equals a direct pocket build (577 files, identical pages, no broken links). The kit costs about 15 GB per bigger drive.

- **File system: exFAT.** Readable and writable on Windows, Mac, modern Linux and Android, and handles files over 4 GB. FAT32 sticks cannot hold the big collections; the maintenance guide warns about this.
- **Several identical copies, at least two media types, in different places,** and more copies made to pass on. One master is built and verified, then mirrored; copies are checked against `CHECKSUMS.sha256`.
- **Size:** 2 TB for the full master (room to grow); copies sized by edition.

---

## 8. Maintenance (light)

- **Every 6–12 months:** plug each drive in, run `verify`, open a few files. Drives left in a drawer can degrade silently; this catches it while other copies are still good.
- **Optional refresh** while the internet works: update key items on the master, regenerate checksums, re-mirror. For a single drive, running `make-arc` again adds the items new in the catalog.
- **Version log** in `VERSION.txt`.
- **On the drive:** `arc/system/MAINTENANCE.txt` (source: `scripts/drive/MAINTENANCE.txt`), plain text, written for a stranger (phase 6, 21 Nov 2026): open it, check, repair a file from another copy, make a copy (with how to see and fix the FAT32 trap), put it on an Android phone, why a pocket copy can't be cut from a bigger drive, share it over Wi-Fi (advanced), storing, when something doesn't work, and Part 2 (refresh or rebuild with the recipe: `download.py --bundle all` into the archive, `assemble.py --bundle <edition>`).
- **Sharing over Wi-Fi:** `arc/Share over Wi-Fi (Windows).bat` runs the everyday launcher with `ARC_SHARE=1`, and `arc/Share over Wi-Fi (Mac).command` (Linux: `open-knowledge-arc.sh --share`) does the same: kiwix-serve listens with `-i all` instead of `-i 127.0.0.1`, and the window lists this computer's addresses for the phones. The everyday launcher never asks the firewall question.

---

## 9. The tiny card and the paper copy

One printed page, kept with each drive: the French emergency numbers, what the arc is, how to open it on a computer and on an Android phone. Built with the website (phase 6, 21 Nov 2026): `arc/site/card.html`, linked from Keep it alive. It prints on one A6 sheet (105 x 148 mm, a quarter of A4; checked by printing to PDF), and also has blank lines for the local FM frequencies of the stations that carry official alerts, how to keep it alive, the edition and build date, and a strip to cut off and stick on the drive ("Offline library: open 1 START-HERE").

**A paper copy** (24 Nov 2026, replacing the "paper layer, later" of D13). Paper needs no power, but the arc is far too big to print (the guides alone come to tens of thousands of pages). So the catalog's `paper` column marks the guides worth printing, in two sets: `first`, the essentials (8 guides, 216 pages: first aid, psychological first aid, safe water, heat, poisonous mushrooms, the Swedish crisis brochure), and `more`, if there is paper and ink to spare (21 guides, 1,545 pages: stress, nutrition, seeds and compost, animals, bread and cheese, toilets, survival, warmth, solar, mending, map and compass, units, Morse, teaching phonics). Only single PDFs with real text in the pocket edition, so every drive has them; page counts come from `about`, and the catalog test keeps `first` within 400 pages and `more` within 2,000. The page "Print a paper copy" (`arc/site/paper.html`, linked from Keep it alive) lists them in the site's order with pages, a running total and the sheets needed double-sided, a box to tick, and the books worth buying printed (`frontdoor/paper-books.csv`: *Where There Is No Doctor*, field guides to wild plants and birds, an amateur-radio handbook, *Machinery's Handbook*). It prints as a checklist. START-HERE.txt lists the first set; MAINTENANCE.txt step 8 explains. Multi-file books (the Hesperian chapters) are not marked: there is no one file to print, and the whole *Where There Is No Doctor* is better bought printed.

---

## 10. Later forms

- **Station:** the same drive served over Wi-Fi from a small box with its own power, so any phone or laptop nearby reads it in a browser. Location undecided, so it must work anywhere. Compare a plain kiwix-serve box with Internet-in-a-Box and Project NOMAD. Includes a "take a copy" page (Kiwix app, guides, collections).
- **Paper layer:** done as the paper copy (section 9, 24 Nov 2026).
- **Download website:** where people can download the arc while the internet works. Not a priority. Meanwhile the recipe itself is the way to get an arc (D15): anyone with the public repository runs `make-arc` and builds their own drive from the publishers' sites.
- **Other language editions:** French first (`catalog/deferred-non-english.csv`).
- **AI helper:** a local model that searches and explains the arc's own content, and nothing else. Agreed in principle on 25 Nov 2026, designed on 7 Dec 2026, built later: section 13 (D18, D23) and `docs/ai-helper.md`.

---

## 11. Decisions

| # | Decision | Outcome |
|---|---|---|
| D1 | Library launcher | **Library server + browser** (19 Nov 2026). Prototype done on Windows (section 12). |
| D2 | Drive types and count | **Deferred by the owner** (19 Nov 2026). exFAT, sized from the editions. |
| D3 | Locations of the copies | **Deferred** (19 Nov 2026). |
| D4 | Personal documents | **None** (17 Nov 2026). |
| D5 | Interface language | **English** (17 Nov 2026, confirmed 21 Nov 2026). Other language editions later. |
| D6 | Videos | **Included** (17 Nov 2026); now shelves (Videos, Films). |
| D7 | Maps scope | **France in full detail** (17 Nov 2026). |
| D8 | Scope | **Layered knowledge ark** (19 Nov 2026); layers size the editions. |
| D9 | Quality bar | **Per collection after a recorded spot check** (19 Nov 2026); the first-aid guides (formerly Tier 1) item by item; community content labelled. Since D14 the spot checks are a record, not a gate. |
| D10 | Vision | **Offline learning website on a drive, for anyone who has a copy** (21 Nov 2026). Replaces the family crisis kit: the Emergency door, "needed in minutes" Tier 1, the emergency binder and the family-only audience. |
| D11 | Entry point | ~~START-HERE first, one double-click for the full library~~; four items at the top of the drive (21 Nov 2026). **Superseded by D19** (25 Nov 2026). |
| D12 | Navigation | **Subjects → topics → items, format shelves, doors; generated from catalog tags** (21 Nov 2026). |
| D13 | Forms | **Drive copy first, then pocket arc; station, paper, download website later** (21 Nov 2026; the paper copy was added 24 Nov 2026, section 9). iPhones not designed for; Wi-Fi sharing secondary. |
| D14 | Gate | **The catalog is the gate** (owner, 21 Nov 2026): "no [sign-off gate], just make it full and as we add content it should automatically be included". Replaces D9's sign-off gate; `reviewer` is a record. |
| D15 | Make your own arc | **Public recipe** (owner, 21 Nov 2026): the repo will be made public; `make-arc.py` builds an edition onto anyone's drive. Files from sites that block scripts are hosted in the repo (`hosted/`). |
| D16 | Pocket copies | **Every drive bigger than pocket can make a pocket copy offline, without Python** (owner, 22 Nov 2026), carrying the pocket edition's Wikipedias in its pocket kit (+8 GB since 24 Nov 2026; +15 GB before). Section 7. |
| D17 | Look and feel | **Learning app** (owner, 22 Nov 2026, from three mockups: library, field manual, learning app): bright subject tiles with icons, a starting question with quick ways in, learning paths, guides described by what is inside, system fonts, dark mode. **Day and night** (owner, 9 Dec 2026): in the full library a switch in the top bar offers Auto (the device's own setting, the default), Day and Night; the choice is kept in that browser and applies before a page is drawn (one small inline script on the served pages, rule 4). The drive's own pages (no script) and the guides' PDFs follow the device or the PDF viewer; encyclopedia articles keep their publisher's colours (owner). **Search on the drive's own pages** (same day): every page has a plain form to `arc/site/search.html`, the only page on the drive with an inline script (rule 4; START-HERE's check for a running library went with D19). |
| D18 | AI helper | **A helper that searches and explains the arc's content, 100% based on that content** (owner, 25 Nov 2026). Never a source of its own, never the only way to anything, optional. Built later, after the "one door, one website" redesign, which is its foundation. Section 13. |
| D19 | One door | **The launcher first, the fallback page second** (owner, 25 Nov 2026, after the first test on Windows: START-HERE, then a `.bat`, a black window and a second browser was confusing). The top of the drive: `1 Open Knowledge Arc (Windows).bat` / `(Mac).command`, `2 If nothing opens.html` (no script), `arc/`. On Windows the `.bat` checks that PowerShell may run `arc/system/open-knowledge-arc.ps1` and starts it hidden; it shows one small window, starts kiwix-serve hidden and opens one browser (the drive's Firefox, else the computer's); if PowerShell cannot run it, the same `.bat` runs the library the old way, in its console. Step 2 of the "one door, one website" redesign (mockup approved 25 Nov 2026); steps 3-5 (collections shown under the arc's bar, one search, checked deep links) follow. Supersedes D11. |
| D20 | One search | **Every search opens one results page in the arc's design** (owner's go, 25 Nov 2026; step 4 of the redesign, mockup screen 7): topics, guides on this drive, then each collection grouped, page titles for collections without a full search, community answers last in their own box. Kiwix's own results page is only the fallback. Section 4, "Search and indexing: what to fix". |
| D21 | Reading inside the arc | **A collection's pages open under the arc's bar** (owner's go, 25 Nov 2026; step 3 of the redesign, mockup screen 6): every link to a collection (topics, shelves, paths, search results, the library home's list) goes through `site/read.html`; the page keeps its collection's look. Guides (PDFs) keep opening full window. Section 4. |
| D22 | Checked deep links | **Each topic links to articles inside the collections that we picked and checked** (owner's go, 25 Nov 2026; step 5, mockup screen 5, "In the encyclopedias"): `frontdoor/deeplinks.csv`, checked by hand in the pinned version, verified again by the build against the drive's own collection. Never auto-included unchecked. Section 4. |
| D23 | AI helper design | **Designed with the owner** (7 Dec 2026), building on D18: four layers in v1 (search by meaning, ask the library, explain this page, follow-up discussion); retrieval first, answers only from about five passages with a source after every sentence, checked in code; small Apache-2.0 models run by llama.cpp from the drive, started on demand from the small window; **core and up** (pocket unchanged); **8 GB of memory** at least; phases A0-A2 now, A3 on after the walkthrough and the core build. **Narrowed 9 Dec 2026 (owner, after A2):** v1 = search by meaning with a re-ranker, shown as labelled search results; no written answer until a setup passes the pass marks. `docs/ai-helper.md`; section 13. |

---

## 12. Launcher prototype (D1), Windows, 20 Nov 2026

*Since 25 Nov 2026 (D19) the launchers are `1 Open Knowledge Arc (Windows).bat` (with `arc/system/open-knowledge-arc.ps1`, the small window) and `1 Open Knowledge Arc (Mac).command`, repo `launchers/open-knowledge-arc.*`, Linux `arc/open-knowledge-arc.sh`; the names below are history.* *Tested on the v0.2 layout on 20 Nov 2026. In phase 3 (21 Nov 2026) the launchers became `2 Open full library (Windows).bat` and `2 Open full library (Mac).command` at the top of the drive (repo: `launchers/open-full-library.*`), with `arc/open-full-library.sh` for Linux; the server is in `arc/software/<os>/`, the collections in `arc/collections/`, the home page in `arc/system/`, and the log is `%TEMP%\knowledge-arc.log`. Re-run on Windows on 21 Nov 2026 from a scratch build of five real items: `verify` ALL GOOD (65 files, with both `verify.ps1` and `verify.sh`), the renamed launcher started the library and its browser helper (`cmd /c ""… Open full library (Windows).bat" :openbrowser"`, quoting intact despite the spaces and brackets), a search returned results, and stopping the server stopped the address. A second drive built from the first drive's `arc/system/recipe` copy (outside git) came out identical; running the recipe from the drive itself is refused. Mac and Linux launchers still untested. The findings below still apply; paths below are the v0.2 ones.*

**How it works.** `OPEN-LIBRARY.bat` (in `launchers/`, copied to the drive root by `assemble.py`) lists every `.zim` in `01_LIVING/zim`, `02_KNOWLEDGE/zim` and `02_KNOWLEDGE/maps`, and starts `90_SOFTWARE/windows/kiwix/kiwix-serve.exe -i 127.0.0.1 -p 8642 -b -k -c 99_SYSTEM/library-home.html <zims>`. It waits until the server answers, then opens the default browser on `http://127.0.0.1:8642/`. The window stays open while the library runs, and closing it stops the server. The server's messages go to `%TEMP%\family-library.log`. The server comes from catalog rows T9-001..004 (kiwix-tools 3.8.1 for Windows, 3.8.2 for Mac and Linux), which `assemble.py` unpacks.

**The library home page** (`99_SYSTEM/library-home.html`, built by `scripts/libraryhome.py` on every build) replaces Kiwix's welcome page:
- one search box over the checked English collections
- a separate, labelled "Community answers" area with its own search (CONTRIBUTING.md, quality bar)
- the list of collections, with the ones the search can't reach marked "open it to browse", and any the server could not open marked as possibly damaged

It's needed because Kiwix's own welcome-page box only filters the list of collections, and the bar inside a collection searches only that collection. A reader would never reach the cross-collection search.

**Not searchable from the box** (packages built without a full-text index, checked in the Kiwix feed 20 Nov 2026): iFixit (T2-012), USDA canning (T2-011), CIA Factbook, PhET, all LibreTexts, Khan Academy, CrashCourse, all-Gutenberg, the maps. Kiwix silently skips them in a search, so they must be opened and browsed. Low-tech Magazine is tagged with 11 languages, so it stays out of the shared search. The page reads both facts with `kiwix-manage` when the build runs on Windows.

**Tested on Windows 11 from a scratch test drive** (not yet from a real exFAT drive):

| Check | Result |
|---|---|
| Starts from the drive, relative paths, any drive letter | yes |
| Launched in its own console window, as a double-click does | yes. Windows Terminal shows the window's title, which asks the reader to keep it open while reading (the v0.2 wording; renamed with the launchers in phase 3). |
| Browser opens by itself | the launcher waits for the server, then calls the default browser. The owner should confirm the tab appears. |
| Closing the window stops the library | yes: the address stops answering and no kiwix-serve is left running |
| Firewall prompt | none. The server listens on 127.0.0.1 only and no firewall rule was created. |
| Search across collections from the home page | yes: typed in the box, results come from every listed collection, each marked "from <collection>" |
| Mac and Linux archives | unpacked: three plain binaries each (no symlinks, no library folders) |
| Damaged package | see "Damaged packages" below: skipped or contained, the rest of the library keeps working |

**Damaged packages** (tested 20 Nov 2026 with kiwix-serve 3.8.1, on deliberately damaged copies of real ZIMs):

| Damage | What happens with `-k` |
|---|---|
| Empty file (an interrupted copy) | skipped at start ("Skipping invalid ..."), the others are served |
| Cut off halfway (an interrupted copy) | skipped at start |
| Header, first 2 MB or last 2 MB zeroed | skipped at start |
| 3 × 256 KB zeroed in the middle (bit rot) | loads. About 1 page in 80 shows Kiwix's "Page isn't working" error. The server survived several hundred page loads, and searches including that package still worked. |

Without `-k`, one empty file stops the server from starting at all, so both launchers keep `-k`.

**Trap, fixed:** `/search` answers "No such book" (error 400) for the whole search if it names one book the server skipped. One damaged file would have broken the home page's main search box. The home page now carries a small inline script that reads the server's own list of loaded books (`/catalog/v2/entries`), drops the missing ones from the search forms, and marks them in the list: "Could not be opened: this file may be damaged". It only removes entries. If the list can't be read or looks incomplete (its count must match `totalResults`), the page stays as built. Checked in Chrome: with a truncated book, search works across the others and the book is marked. With all books good, nothing changes.

**Traps found:**
- A Kiwix `library.xml` whose paths contain folders (`../02_KNOWLEDGE/zim/x.zim`) makes kiwix-serve 3.8.1 put the folder into each book's web address, and every link returns 404. The launcher therefore passes the ZIM files directly. 51 ZIMs come to about 2,700 characters, well within the 8,191-character Windows limit.
- Kiwix's interface follows the browser's language (it appeared in Spanish on this PC). The home page is always English.

**Owner test on a real drive:** double-click `OPEN-LIBRARY.bat`, check that the browser tab opens by itself, search for something, close the black window, then check that `127.0.0.1:8642` no longer answers.

**Not done yet:**
- Mac (`OPEN-LIBRARY.command`) and Linux (`open-library.sh`) launchers are written but untested. On a Mac, check that macOS lets the unsigned kiwix-serve run from the drive.
- Sharing with phones over Wi-Fi needs `-i all`, which will raise the Windows firewall question. Keep it as a separate launcher so the everyday one never asks.
- Android: the Kiwix app reading a ZIM straight from a USB-C stick (127 GB Wikipedia).

---

## 13. The AI helper (agreed 25 Nov 2026, designed 7 Dec 2026, built later)

*Agreed in principle with the owner on 25 Nov 2026 (D18), after the first test of the arc led to the "one door, one website" redesign. Designed with the owner on 7 Dec 2026 (D23): **the full design is `docs/ai-helper.md`** (models, files on the drive, starting it, indexing, answering step by step, the question set, phases A0-A7). This section is its summary: what it is, the rules it keeps, and where its prerequisites stand.*

### What it is

A local AI on the drive that helps a person **find** things in the arc and **explains** what they read: in simpler words, with an example, or with a few questions to check what they learned. It is **100% based on the arc's content** (owner): it first searches the arc, then reads the pages it found, then answers from those pages only, with links to them. It never answers from its own memory, and it never adds knowledge of its own.

It is a helper on top of the library, never a source in it. The arc stays complete without it (principle 8).

### Rules it must respect

1. **Grounded, or silent.** Every answer comes from pages of the arc and shows them as sources, each linked to its exact place (the page of a guide, the article of a collection). When the arc has nothing on the question it says so ("I could not find this in the library") instead of guessing.
2. **Never the only way.** Every guide, topic and search works without it; the AI can be missing, broken or too slow and nobody loses any knowledge (CONTRIBUTING.md rule 3 holds: start-here guides never depend on software).
3. **Labelled.** Every answer says it was written by an AI helper that can be wrong and that the linked source is what counts. For health questions the source guide comes first, as community answers are labelled today.
4. **Tested before it ships.** A set of real questions per topic, each with the source that should answer it (first aid first), is run against the helper; a model that invents, misses the source or gives unsafe health answers does not go on a drive. The same questions test the arc's search now.
5. **A catalog item.** The model and the program that runs it are catalog rows like any other: publisher, version, licence, size, sha-256 (CONTRIBUTING.md rules 1 and 2). Choosing the model is a content call made at build time from what is current (rule 1), not from memory.

### The design in short (7 Dec 2026, `docs/ai-helper.md`)

- **What people get** (owner): search by meaning ("Closest passages" on the search page), ask the library (an answer with numbered sources, or "not found"), explain this page (simpler words, an example, three questions), follow-up discussion. **v1 (owner, 9 Dec 2026): search by meaning only**, its best 20 sorted again by a small re-ranking model (Qwen3-Reranker-0.6B, about 20 s), shown as search results labelled "not an answer", only once re-ranked, and gated on the re-ranker's score. The A2 trial found no answer setup that meets the pass marks (a 4B model invents, drops warnings or misses dangerous premises), so the written answer and layers 2-4 are held back until one passes on fresh questions.
- **How (the full helper, held back; v1 is the first half, the search):** retrieval first (RAG). The Ask page's own script searches two ways (the existing full-text search, and a new meaning index built once by make-arc over every guide page, WikiMed and the checked deep-linked articles), keeps about five passages, asks a small model to answer from them with a source after every sentence, and removes any sentence without one. Below a score threshold the model is not asked at all.
- **Models** (content call, chosen by the question set): an answer model (leading choice Qwen3.5-4B, Apache-2.0, 2.7 GB) and an embedding model (Qwen3-Embedding-0.6B, Apache-2.0, 0.6 GB), run by llama.cpp's `llama-server` (MIT) on `127.0.0.1:8643` and `:8644`, its own chat page off. **v1 (9 Dec 2026):** no answer model; the re-ranking model (Qwen3-Reranker-0.6B, Apache-2.0, 0.6 GB) runs on `:8643` and also serves the helper's page and the meaning index.
- **On the drive:** core and up (owner), and the builder's choice: make-arc asks "Add search by meaning?" after the edition (owner, 10 Dec 2026; Enter keeps it, `--no-helper` leaves it out); about 3.5 GB more as first designed; **v1 about 1.4 GB plus the meaning index** (266 MB for pocket's guides; core's measured on the core build); engines in `arc/software/<os>/llama/`, models in `arc/software/ai/`, catalog rows pinned by sha-256 like any other item.
- **Starting it:** on demand, a button in the small window ("Start search by meaning" in v1), after a check for 8 GB of memory (owner); a smaller computer gets a plain message and the normal search. Mac and Linux: `arc/Start search by meaning (Mac).command` (or `sh arc/start-search-by-meaning.sh`) in its own window. The served search page links to it under its results (built in A5, 10 Dec 2026).

### Prerequisites

| Area | What must be true | Where it stands (7 Dec 2026) |
|---|---|---|
| **Search** | One search over everything, with results as data the helper can read. | Done (D20): `/search?format=xml` over several collections, `/suggest` for collections without a full-text index. |
| **Exact places** | Every source opens at its exact place, under the arc's bar. | Done: collection articles through the reader (D21); guides indexed page by page (B1), opening at `#page=N`. |
| **Real text** | Every document has a text layer of good quality (rule 5). | Done (B2, 3 Dec 2026): scanned pages read by machine once, checked, kept in `catalog/ocr/`, marked "text read by machine". |
| **Searchable collections** | The helper can only find what the search can find. | iFixit, LibreTexts, Khan Academy, all-Gutenberg and the maps have titles only (section 12). The meaning index does not change that for v1. |
| **Search by meaning** | A meaning index built at build time, never on the reader's computer. | Designed (`docs/ai-helper.md` section 5); built in phase A3. |
| **Runs from the drive** | A portable engine started by the same double-click, nothing installed, no Python (rule 10), on this computer only. | The launcher has room for it (`launchers/open-knowledge-arc.ps1`, start and stop next to the library). A served page may not call another port (kiwix-serve's sandbox policy), so the helper's page is served by its own engine and reads the library across ports: checked in A2 in Chrome and the drive's Firefox (9 Dec 2026). The Ask page needs its own exception to rule 4, written into CONTRIBUTING.md and the tests in A6. |
| **Hardware** | 8 GB of memory (owner, 7 Dec 2026); a weaker computer gets a clear message and the normal search. | Measured in A2 on 4 processor threads: v1's results in about 18 s (re-ranked; nothing shown before them, owner 9 Dec 2026), about 32 s on 2 threads; v1 adds about 2.8-3.1 GB of memory (about 6-7 GB in all with pocket's index). A written answer took 40-60 s and is held back. Phones later. |
| **Power** | The AI empties a battery fast; a convenience, not the main path. | Said on its page. |
| **Space** | About 3.5 GB in core and up as first designed; v1 about 1.4 GB plus the meaning index. | Pocket has about 3.1 GB left under its 29 GB limit and stays without the helper (owner, 7 Dec 2026). |
| **Licences** | The model's and the engine's licences allow passing them on, with no limit on who may use them. | Apache-2.0 models and the MIT engine chosen; checked again when the rows are written. |
| **Lasting** | Open, widely supported formats (GGUF, llama.cpp). | A new edition can swap the model; the arc never depends on it. |
| **Language** | English for this edition. | A model good in French for the French edition. |
| **Privacy** | Nothing leaves the computer: no accounts, no telemetry, no internet. | Same as the library server; not shared over Wi-Fi in v1. |

### The question set

A set of real questions per topic, each with the source that should answer it (first aid first), including questions the arc cannot answer and questions with a dangerous premise: `catalog/questions.csv`, run by `scripts/eval_helper.py` (phase A1, done 7 Dec 2026: 227 questions; 252 since 9 Dec 2026, with A2's 25 held-out questions). It measures today's search now and picks and tests the model later (rule 4 above). First measure, on the pocket drive: typed as a full question, the search finds the right source for 10% of the questions; typed as a few search words, 76% (`docs/ai-helper.md` section 8).

Earlier research (CLAUDE.md, research findings; `docs/ai-helper.md` section 11): Project NOMAD, Survival LLM, Zimi and similar. None fits as is: the helper must run from the drive with nothing installed and use only the arc's checked content.
