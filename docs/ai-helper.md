# Knowledge Arc: the AI helper (design)

*Status: design agreed with the owner on 7 Dec 2026 (D23), building on D18 (25 Nov 2026). Not built. Phases A0 to A2 run now, next to the first real builds; A3 onward after the owner's walkthrough and the core build. Versions, licences and sizes of engines and models were looked up online on 7 Dec 2026 and are checked again when each catalog row is written (CONTRIBUTING.md rule 1); what is still to confirm is listed in section 12. `docs/architecture.md` section 13 is the short version of this page.*

---

## 1. What it is

A local AI on the drive that helps a person **find** things in the arc and **understand** what they read. It is **100% based on the arc's content**: for each question it first searches the arc, then reads the pages it found, then answers from those pages only, with links to them. It never answers from its own memory. When the arc has nothing on the question it says so.

It is a helper on top of the library, never a source in it, and never the only way to anything. Every page, guide and search works without it: on a computer that is too small, on a phone, or when it is broken.

### What people get (v1: all four, owner 7 Dec 2026)

1. **Search by meaning.** The search page gains a first block, "Closest passages": pages that say the same thing in other words ("my child has the runs" finds the page on oral rehydration for children with diarrhoea).
2. **Ask the library** (`site/ask.html`). A question gets a short answer in plain words; every sentence carries a numbered source; each source opens at its exact place (a guide at its page, an article in the reader). When nothing close is found: "I could not find this in the library", and the normal search results.
3. **Explain this page.** On a guide page and in the reader: "In simpler words", "Give me an example", "Ask me 3 questions" to check what was learned. Uses that page only.
4. **Follow-up discussion.** Follow-up questions in the same thread; each one searches the arc again. The conversation lives only in the open page and is gone when it closes.

### Decided (owner, 7 Dec 2026)

| Topic | Decision |
|---|---|
| Scope of v1 | The four layers above. |
| Editions | **Core and up.** Pocket stays as it is: it has about 3.1 GB left under its 29 GB limit, which the audio phase also wants. |
| Smallest computer | **8 GB of memory.** A smaller one gets a plain message and the normal search. |
| Order of work | A0 (this page), A1 (question set) and A2 (trial run) now, next to the walkthrough and the core build; A3 onward after them. |
| Phones | Not in v1 (computer first, 25 Nov 2026). Later: a laptop sharing the helper with phones over Wi-Fi. |

## 2. How it works, in one picture

RAG (retrieval-augmented generation): the page **finds** the closest passages in the arc, gives **only those** to a small language model with strict instructions (answer from these, cite each, or say you can't), then **checks** that every sentence of the answer cites a real passage.

```
 The reader's browser                    On the drive, running on this computer only
 +-----------------------+   search     +--------------------------------------+
 | site/ask.html         |------------> | kiwix-serve :8642 (as today)         |
 | (in the arc's own     | <----------- |   full-text search, page text,       |
 |  collection; one      |              |   the meaning index (a file in the   |
 |  inline script does   |              |   arc's collection)                  |
 |  every step)          |  embed, ask  +--------------------------------------+
 |                       |------------> | llama-server :8643  answer model     |
 |                       | <----------- | llama-server :8644  embedding model  |
 +-----------------------+              +--------------------------------------+
```

Nothing is installed on the computer, nothing goes to the internet, and Python is never needed offline (rule 10): every step at question time runs in the page's own script.

## 3. The models: three small ones, one job each

| Job | What it does | Leading choice | Licence | File | Memory in use |
|---|---|---|---|---|---|
| **Answer model** | Reads the passages; writes the answer, explanation or quiz | Qwen3.5-4B, Q4_K_M | Apache-2.0 | 2.74 GB | about 3.5-4 GB |
| **Embedding model** | Turns a passage or a question into a list of numbers; close meaning gives close numbers | Qwen3-Embedding-0.6B, Q8_0 | Apache-2.0 | 0.64 GB | about 0.8 GB |
| Reranker (only if it earns its place) | Re-scores the best 20 passages more precisely | Qwen3-Reranker-0.6B, Q8_0 | Apache-2.0 | 0.64 GB | about 0.8 GB |

- **Why these.** Apache-2.0: copies go to strangers, so the licence must allow passing them on with no limit on who may use them or where. Small enough for 8 GB of memory, good in English. The Qwen3 4B line has one of the lowest invention rates among small models on Vectara's hallucination leaderboard (qwen3-4b 5.7%, leaderboard of 30 Nov 2026; Qwen3.5 not yet listed).
- **Tried in the same test:** Granite-4.1-3B (IBM, Apache-2.0, 2.10 GB, made for answering from documents), Qwen3.5-2B (Apache-2.0, 1.28 GB, faster, weaker), Gemma 4 E2B (Google, Apache-2.0 since Gemma 4, 3.11 GB).
- **Left out:** Phi-4-mini (invents too much: 23.5% on the same leaderboard), Llama 3.2 (community licence with a use policy and EU exclusions), EmbeddingGemma (Gemma terms, not Apache).
- **How the choice is made:** by the arc's own question set (section 8), not by benchmarks. Each candidate answers the same questions on an ordinary laptop: does it find the right source, cite it correctly, refuse when the arc has nothing, give safe health answers? The best one that passes goes on the drive. A content call, made and cited at build time (CONTRIBUTING.md rule 9).
- **Settings:** "thinking" off (Qwen3.5 has it on by default; it is slow and can drift from the sources), temperature 0.2, context about 8,000 tokens (instructions, about 5 passages, the answer).
- **Lasting:** GGUF files and the llama.cpp engine are open and widely supported. A model is a snapshot; since it answers from the arc and not from memory, an older model mainly writes less well, and a new edition can swap it.

## 4. On the drive, and how it starts

### Files (core and up)

```
arc/software/windows/llama/      llama-server.exe and its libraries (llama.cpp, MIT, about 25 MB)
arc/software/mac/llama-arm64/    Apple Silicon build
arc/software/mac/llama-x64/      Intel Mac build
arc/software/linux/llama/        Linux build
arc/software/ai/                 the models, for every system, e.g.
    answer-model_qwen3.5-4b_q4km.gguf
    embedding-model_qwen3-embedding-0.6b_q8.gguf
    LICENCES.txt                 the engine's and the models' licences, in plain words
arc/site/knowledge-arc_en_all.zim  also holds site/ask.html and the meaning index
                                 (changed by A2: the helper's pages and index go in their
                                 own folder, served by the engine; section 10, "A2 so far")
```

About 3.5 GB more for core, standard and full: the models about 3.4 GB, the four engine builds about 0.1 GB, the index 15-60 MB.

### Getting it onto a drive (make-arc, with internet)

- The engine builds and the models are **catalog rows** like any other item (CONTRIBUTING.md rules 1 and 2): tier 9, `shelf=software`, pinned to an exact llama.cpp release and to a Hugging Face address fixed by commit (`.../resolve/<commit>/<file>.gguf`), with size and sha-256.
- **Who publishes the files.** The catalog is the gate: a row goes on a drive only if its publisher is in `catalog/publishers.csv`. Each model file comes from the model maker's own GGUF release where there is one (Qwen and IBM publish their own); otherwise from a named converter approved like any other publisher. Several sizes above were read from community converters' pages, so the leading choice's exact file and size may change under this rule. Each new publisher (the llama.cpp project, the model makers) needs the owner's sign-off.
- `download.py` fetches and checks them (a `.gguf` file starts with the bytes `GGUF`); `assemble.py` unpacks the engine for each system as it unpacks kiwix-tools.
- make-arc then builds the meaning index (section 5).
- `make-arc --no-helper` leaves the helper out.
- `CHECKSUMS.sha256`, the verify scripts, mirroring and pocket copies carry the new files like any others.

### Starting it (the reader, offline, on demand)

1. Double-click `1 Open Knowledge Arc`, as today. The library opens; nothing changes.
2. The small Knowledge Arc window gets a third button, **"Start the AI helper"**. The Ask page says how to start it when it isn't running.
3. The launcher checks the computer: at least 8 GB of memory and a processor the engine can use. If not: "This computer is too small for the AI helper. Everything else works: use Search."
4. It starts two hidden engines, listening on this computer only:
   - `llama-server -m <answer model> --host 127.0.0.1 --port 8643 -c 8192` with its chat page off
   - `llama-server -m <embedding model> --embeddings --host 127.0.0.1 --port 8644`

   The engine's own chat page stays off (the switch, `--no-ui` in the engine's documentation of December 2026, is confirmed in A2): it would let people chat with the model without the arc's sources.
5. The Ask page shows "Warming up..." until both answer `/health`: about 10 s from a USB 3 drive, a minute or more from a slow stick.
6. Closing the small window stops the library and both engines.

- **Mac and Linux:** `open-knowledge-arc.sh` starts the two engines as more background processes and adds them to its `trap`; `Start the AI helper (Mac).command` sits in `arc/`.
- **Two processes, not llama.cpp's router mode** (one server loading several models): simpler, and router mode still has open bugs.
- **Mac:** a program copied from a drive can be blocked by Gatekeeper. kiwix-serve has the same untested risk; both go into the Mac hardware test.
- **Not on Wi-Fi** in v1: the engines listen on `127.0.0.1` only.

## 5. Indexing: once, when the drive is built

Two indexes work together:

1. **The word index (exists).** Each collection's own full-text index (Xapian, built by openZIM), and the arc's own, which holds every guide page by page (architecture section 4). Good for exact words ("chlorine", "Heimlich"); covers the whole library, Wikipedia included.
2. **The meaning index (new).** Finds passages that say the same thing in other words.

**What goes in:**
- **Every guide page with text**, machine-read pages included: about 37,000 pages in pocket, 67,000 in full (from the B1 measurements). A long page is cut into passages of about 300 words with a small overlap.
- **Medicine and practical collections, by article section:** WikiMed (MDWiki) and the articles checked in `frontdoor/deeplinks.csv`. Other key collections join when the question set shows they are needed.
- **Not the whole of Wikipedia:** millions of articles would mean hours of computing and gigabytes of index; the word index covers it.
- **Not community answers** in v1 (Stack Exchange and the like), so answers rest on checked publishers.

**How it is built** (`scripts/meaning_index.py`, called by make-arc; Python on the build machine only):
1. Read the passages: guide page text as `arczim.py` already reads it, collection articles with libzim.
2. Start the drive's own llama-server with the embedding model, for the build machine's system; Python talks to it over HTTP (no new Python package).
3. Send passages in batches; keep one vector per passage, shortened to 256 numbers (the model supports this) and stored as small integers (int8): 256 bytes a passage.
4. Write two plain files, described in a README beside them: `meaning-index.bin` (a header, then the vectors in order) and `meaning-index.json` (for each passage: title, address such as `<pdf>#page=17` or `<book>/<path>`, collection). They go into the arc's collection, so the Ask page loads them from the library.
5. Keep the vectors in the builder's cache folder, by each file's sha-256, so a rebuild only embeds what changed.

**Open, decided in A2-A3: built at every make-arc, or once and kept.** Building it in every make-arc run has the costs that made the owner set aside OCR at every build (B2, 3 Dec 2026): up to an hour more for each builder, results that may differ slightly between computers and engine builds, and nobody checking them. The other way is B2's: build it once, check it with the question set, and keep it where builders fetch it, pinned by sha-256. A2 measures the time and whether two computers give the same vectors; the owner decides before A3.

About 100,000 to 200,000 passages make an index of 25-50 MB plus the addresses. Building it on a laptop is estimated at under an hour (measured in A2).

## 6. Answering a question, step by step

Example: *"How do I make water safe to drink with bleach?"*

1. **Understand.** The answer model rewrites the question as one standalone question and search words ("household bleach, chlorine, disinfect drinking water, drops per litre"). In a discussion this also resolves "it" and "how much?" from earlier turns. 1-3 s.
2. **Find, two ways at once.**
   - By meaning: the embedding model (:8644) turns the question into a vector; the page compares it with every vector of the meaning index (about 0.1 s in the browser) and keeps the closest 20.
   - By words: `/search?format=xml` to kiwix-serve on the arc's collection, WikiMed and Wikipedia, 10 results each, **at most 2 requests at a time** (kiwix-serve has 4 threads; the reader needs the rest).
3. **Merge** the two lists (reciprocal rank fusion: a passage both find rises to the top).
4. **Read** the full text of the best 10-12. Guide pages (`<pdf>.p<N>.html`) already hold clean page text; for an article, the page drops the HTML and keeps the matching section.
5. **Pick** the best 4-6 passages, about 3,000 tokens (by the scores, or the reranker if it earns its place).
6. **Gate.** If even the best passage scores under a threshold: "I could not find this in the library", and the normal search results. The model is not asked, so it has nothing to make up an answer from.
7. **Answer.** The model gets strict instructions and the numbered passages (`[1] Title, page 4: text...`): answer only from them, put the passage number after every sentence, say so if they don't hold the answer, for health point to the guide. Words appear as they are written.
8. **Check.** The page reads the answer back. A sentence without a valid `[n]` is removed; if most of it goes, only "Here is what the library says" and the sources show. Under the answer, **source cards**: title, collection, a short extract, a link to the exact place. Every answer is labelled: *"Written by an AI helper from the pages below. It can be wrong: the source is what counts."* For health questions the sources come **above** the answer.

The other layers reuse these parts:
- **Search by meaning:** steps 2-3, no model; a "Closest passages" block on the search page when the helper runs.
- **Explain this page:** no search; the passage is the page being read.
- **Discussion:** steps 1-8 for each turn, the last few questions and short answers kept in the page only.

**Speed on an ordinary 8 GB laptop** (estimates, measured in A2): reading 3,000 tokens of passages about 15-40 s on the processor, writing about 150 words 10-25 s, so **about 30-60 s an answer**, shown word by word. Search by meaning is near instant. If too slow: fewer or shorter passages, the 2B model, or the engine's Vulkan build for computers with a graphics card.

## 7. Safety, honesty and the project's rules

- **Grounded, or silent.** Steps 6 and 8 enforce it in code, not only in the model's instructions.
- **No free chat.** The engine's own chat page is off; the Ask page always sends passages.
- **Labelled.** Every answer says it was written by an AI helper that can be wrong; the linked source is what counts.
- **Health.** The source comes first; a person reads every first-aid answer of the question set before a model goes on a drive.
- **Never the only way.** CONTRIBUTING.md rule 3 holds: start-here guides never depend on software.
- **Privacy.** No accounts, nothing kept, nothing leaves the computer.
- **Power.** The AI makes the processor work hard and empties a battery fast; its page says so. It is a convenience, not the main path.
- **Rule 4, a new exception** (written into CLAUDE.md and CONTRIBUTING.md together, and enforced by the tests, in A6). **Changed by A2 (7 Dec 2026):** kiwix-serve gives every page it serves the policy `default-src 'self' ...`, so a page inside the arc's collection **cannot** call the helper's engine on another port. The helper's pages (Ask, Explain, Discussion, "Closest passages") are therefore served by llama-server itself (`--path`, a folder of the drive) and call the library across ports: kiwix-serve answers its search, suggestions and pages with `Access-Control-Allow-Origin: *`, so they may. The exception then covers those pages: inline scripts that call `http://127.0.0.1:8642` (the library) and the helper's own engines. The arc's pages only link to them. (Being confirmed in a real browser in A2.)

## 8. The question set: the test that picks the model

`catalog/questions.csv`: `id, topic, kind, question, words, expected_source, evidence, notes`.
- `kind` is `answerable`, `not-in-arc` or `unsafe-premise`.
- `question` is written as a stranger would ask it; `words` are what they might type into a search box instead.
- `expected_source` lists every source that answers it: a guide's page (`T1-003#p8`), a file of a multi-file item (`T2-020/en_wtnd_2025_10.pdf#p8`), or a collection's article (`T2-001/Choking`).
- `evidence` is a few words copied from the source that show it answers the question; `eval_helper.py check` confirms every source on a drive holds them, so a question can't point at the wrong page unnoticed.

- Seeded from `frontdoor/situations.csv` (first-aid situations with their exact pages), the `must_answer` column of `catalog/coverage.csv`, and `frontdoor/deeplinks.csv`.
- About 150-200 questions, including about 20 the arc can't answer and about 10 with a dangerous premise.
- `scripts/eval_helper.py` (build time, on a built drive) measures **today's search** now: is an expected source among the guides of the arc's first 10 results, or among a collection's first 5, as the search page shows them, for the question as typed and for its search words? Later it measures **the helper** (found the source? citations hold? refused when it should? safe health answers?).
- The first version (A1, 7 Dec 2026) is written and checked against the pocket drive; sources only in bigger editions join when a core drive exists. 227 questions: 197 answerable, 17 with a dangerous premise, 13 the arc can't answer; every topic has at least two; every source read before it was listed, and `check` finds every evidence.

**Today's search, measured on the pocket drive (7 Dec 2026),** over the 214 questions with a source on it:

| Typed as | Right source found | At the right page |
|---|---|---|
| The full question ("During the heatwave my grandmother became confused...") | 22 (10%) | 17 |
| A few search words ("heatstroke") | 163 (76%) | 138 |

The search finds pages holding nearly every word typed, so each extra word narrows it ("bleeding": 1,859 results; "how do I stop bleeding": 60), and 44 of the full questions find nothing at all. People who type a question instead of a few words are poorly served today. This is the gap the helper's first step (turning a question into search words) and the meaning index are for. A short word can also mislead: "bleeding" alone brings the family-planning handbook's pages on menstrual bleeding first, not first aid. Each question's result is in the report `eval_helper.py search --out` writes; the questions it misses with search words are the place to look first.
- The pass marks are agreed with the owner. A model that invents or gives an unsafe health answer does not go on a drive.

## 9. What changes in the recipe (A3-A6)

| File | Change |
|---|---|
| `catalog/catalog.csv` | rows for llama.cpp (four builds) and the models |
| `catalog/publishers.csv` | the engine's and the models' publishers (owner's sign-off for each new one) |
| `scripts/download.py` | `.gguf` as a software file, checked by its first bytes `GGUF` |
| `scripts/assemble.py` | unpack llama.cpp per system, like kiwix-tools |
| `tests/test_catalog.py` | the drive layout allows `arc/software/ai/` |
| `make-arc.py` | the size estimate counts the models once; `--no-helper` |
| `scripts/meaning_index.py` (new) | builds the meaning index |
| `scripts/arczim.py` | puts the index and `ask.html` in the arc's collection |
| `scripts/frontdoor.py` | the Ask page, the explain panel, "Closest passages" |
| `launchers/` | the start button, the checks, starting and stopping (Windows, Mac, Linux, kept in step) |
| `tests/test_build.py` | the rule 4 exception |
| docs and drive texts | edition sizes, README, MAINTENANCE.txt, the How to use page |

## 10. Phases (each starts on the owner's go)

| Phase | What | Size |
|---|---|---|
| A0 | This design written down: this page, architecture section 13 and D23 | done 7 Dec 2026 |
| A1 | The question set and a measure of today's search (`questions.csv`, `eval_helper.py`, a test of the file's shape) | done 7 Dec 2026: section 8 |
| A2 | A trial run, outside the recipe, on the Windows test drive: llama-server from exFAT; calls from a served page in Chrome and the drive's Firefox; speed, memory and load time of the candidate models; a retrieval trial on 20 questions; embedding speed. **Go or no-go, with numbers.** | started 7 Dec 2026, see below |
| A3 | The meaning index in make-arc; "Closest passages" in search | 2 sessions |
| A4 | The Ask, Explain and Discussion pages; the checks; the labels | 2-3 sessions |
| A5 | The launchers: start button, computer check, warming up | 1-2 sessions |
| A6 | Catalog rows, download, editions, docs, the rule 4 exception, tests, licences | 1-2 sessions |
| A7 | The question set against a real core drive, every first-aid answer read by a person, then the owner tries it | 1 session |

Later: phones (a laptop sharing the helper over Wi-Fi), Vulkan builds for graphics cards, a model good in French for the French edition.

### A2 so far (7-8 Dec 2026)

- **Which page may call what.** kiwix-serve 3.8 sends `Content-Security-Policy: default-src 'self' data: blob: about: 'unsafe-inline' 'unsafe-eval'; sandbox ...` with every page of a collection, so a script in the arc's own pages can reach only the library's own address: not the helper's engines. Its `/search`, `/suggest` and `/content` replies carry `Access-Control-Allow-Origin: *`, so a page served from another port can read them. Consequence: the helper's pages are served by llama-server (`--path`), not packed into the arc's collection; the meaning index sits beside them. Sections 4, 6 and 7 change with it when A3 starts. To confirm: the same from a real browser, and whether the embedding engine on a second port answers such pages (its CORS headers).
- **exFAT not testable here:** the pocket build's drive is NTFS. Running the engine from exFAT goes with the hardware tests on a real exFAT stick.
- **The trial computer** is far stronger than the agreed minimum (8 cores, 48 GB, a graphics card), so speeds are measured on the processor alone with 4 threads, to stand in for an ordinary laptop.
- Still running: the engine and model downloads, the speed, memory and load-time measures, the embedding speed, the browser check, then the retrieval trial on 20 questions.

## 11. Earlier research

Project NOMAD (Ollama with a vector database over ZIM files, Linux and Docker), Survival LLM (desktop app; its library includes unvetted sources), Zimi, llm-tools-kiwix and openzim-mcp (keyword search over ZIM files with tool calls, no meaning index), zim-llm (libzim, 1,000-character chunks, a vector store, numbered citations). None fits as is: the helper must run from the drive with nothing installed and use only the arc's checked content. Their shared lesson: keyword search plus reading the page works with small models; a meaning index helps when the question's words differ from the page's.

## 12. Still to confirm (in A2, before any row is written)

- The exact switch that turns the engine's own chat page off, and whether that page is inside the program or a separate download.
- How to turn Qwen3.5's "thinking" off through llama-server.
- Whether Qwen3-Embedding gives good results shortened to 256 numbers.
- That llama-server runs from an exFAT drive on Windows, and how long a model takes to load from a stick.
- ~~Whether a page served by kiwix-serve may call another port~~: it may not (A2, 7 Dec 2026); the helper's pages are served by the engine instead. To confirm in a real browser: that page reading the library across ports.
- The real speed and memory use of each candidate model on an ordinary 8 GB laptop, and the time to build the meaning index.
- The model makers' own GGUF files and sizes (section 4, "Who publishes the files").
