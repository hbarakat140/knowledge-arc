"""The meaning index of the AI helper's search by meaning (docs/ai-helper.md
sections 5 and 6, v1). Build time only: Python is never needed offline (rule 10).

The index is built once by a maintainer and kept (owner, 9 Dec 2026), as a
pack: one zip file, pinned by sha-256, in blocks by guide file. make-arc
places on each drive the blocks of the guide files that drive holds.

    python scripts/meaning_index.py build --drive "D:\\Knowledge Arc full" --port 8644 \\
            --model <embedding .gguf> --out meaning-pack.zip [--cache <folder>]
        every guide page with text on a built drive, cut into passages, turned
        into numbers by a running llama-server (--embedding, on --port; a
        graphics card makes it about an hour instead of days), written as a pack.
        --cache keeps each file's vectors by its sha-256, so a rebuild only
        embeds the files that changed, and each file's passages, so a stopped
        build run again passes the files it finished without reading them.
    python scripts/meaning_index.py place --pack meaning-pack.zip --drive "D:\\Knowledge Arc core"
        writes arc/software/ai/www/index/ for the guide files on the drive (by
        the sha-256 in arc/system/CHECKSUMS.sha256); lists the files with no block.
        Refuses a pack made with another embedding model than the drive's
        (arc/software/ai/embedding-model_*, or --model-sha). assemble.py runs it.

The pack (format 1):
    pack.json       model, its sha-256, numbers a passage, passage words and
                    step, date; blocks [{sha256, path, passages}] in order
    vectors.i8      the passages' numbers, int8, `dims` bytes a passage, in order
    passages.jsonl  one line a passage: {"path", "page", "item", "text"}
On the drive (arc/software/ai/www/index/, read by the search-by-meaning page):
    info.json       how many passages, numbers a passage, the model, the date
    bits.bin        the sign of every number, 1 bit each (first pass, 128 bytes a passage)
    vectors.i8      the full numbers (the best 500 are re-scored with them, read by byte ranges)
    passages/NNNN.json   1,000 passages a file: [book, subject, address, page, text]
    README.txt      the same, in plain words
"""

import argparse
import concurrent.futures as cf
import datetime
import functools
import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_lib as cl  # noqa: E402

FORMAT = 1
DIMS = 1024
WORDS, STEP = 150, 120      # a passage: 150 words, a new one every 120 (A2)
MIN_WORDS = 15              # pages with fewer words are left out (covers, blank pages)
CAP = 2000                  # characters sent to the engine a passage (garbled tables)
SHARD = 1000                # passages a file on the drive
WWW = f"{cl.ARC}/software/ai/www"
INDEX = f"{WWW}/index"


def cut(words, size=WORDS, step=STEP):
    """[(start, words)]: passages of `size` words, a new one every `step`."""
    if len(words) <= size:
        return [(0, words)]
    out, i = [], 0
    while True:
        out.append((i, words[i:i + size]))
        if i + size >= len(words):
            return out
        i += step


def to_int8(vectors):
    """Unit length, x127, rounded (what the page and the gate were tuned on)."""
    import numpy as np
    x = np.asarray(vectors, dtype=np.float32)
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
    return np.clip(np.rint(x * 127), -127, 127).astype(np.int8)


def sign_bits(i8):
    """1 bit a number (1 = positive), packed 8 a byte, most significant first."""
    import numpy as np
    return np.packbits(i8 > 0, axis=1)


def checksums(drive):
    """{path from the drive's top: sha-256} from the drive's CHECKSUMS.sha256."""
    from mirror import read_checksums
    return {path: sha for sha, path in read_checksums(Path(drive))}


def sha256_of(path):
    from download import sha256_file
    return sha256_file(path)


# ---- build (maintainer, once) ----------------------------------------------

def guide_files(drive):
    """Yield (item id, file or None, drive path) of every guide file on a built
    drive, in catalog order."""
    for item_id, r in drive.rows.items():
        if not r["folder"].startswith(f"{cl.ARC}/guides/") or not drive.on_drive(item_id):
            continue
        if cl.is_multi_file(r):
            for f in cl.part_files(r, drive.root):
                yield item_id, f, f"{cl.ARC}/{drive.guide_path(item_id, f)}"
        else:
            yield item_id, None, r["folder"]


def file_pages(drive, item_id, path, ocr):
    """[(page number or None, text)] of one guide file on the drive, read from
    the file itself as the library indexes it (arczim.guide_pages: whole
    pages, with the scanned pages read by machine): only the pages the
    library has a page for. An HTML book is one page with no number."""
    from arczim import PAGE_TEXT_MIN, guide_pages, html_text
    src = drive.root / path
    if drive.rows[item_id]["format"].startswith("html"):
        return [(None, html_text(src))]
    pages, _machine, _stale = guide_pages(src, ocr.get(path))
    return [(n, t) for n, t in enumerate(pages, 1) if len(t) >= PAGE_TEXT_MIN]


def file_passages(drive, item_id, part, ocr):
    """[{path, page, item, text}] of one guide file, and its title for embedding."""
    r = drive.rows[item_id]
    title = r.get("label") or r["title"]
    path = f"{cl.ARC}/{drive.guide_path(item_id, part)}"
    out = []
    for page, text in file_pages(drive, item_id, path, ocr):
        words = text.split()
        if len(words) < MIN_WORDS:
            continue
        for _start, w in cut(words):
            out.append({"path": path, "page": page, "item": item_id, "text": " ".join(w)})
    return title, out


TEXT_VERSION = 1   # raise when the way a guide's text is read or cut changes


@functools.lru_cache(maxsize=None)
def pypdf_version():
    try:
        from importlib.metadata import version
        return version("pypdf")
    except Exception:
        return ""


def text_key(drive, item_id, path, sha, ocr):
    """A fingerprint of everything that shapes a file's passages, read without
    opening the file: the file, its item, label and format, its machine-read
    pages, the passage sizes and the PDF reader's version."""
    from arczim import PAGE_TEXT_MIN
    r = drive.rows[item_id]
    said = json.dumps([TEXT_VERSION, sha, item_id, path, r.get("label") or r["title"], r["format"],
                       ocr.get(path), WORDS, STEP, MIN_WORDS, PAGE_TEXT_MIN, pypdf_version()],
                      sort_keys=True)
    return hashlib.sha256(said.encode()).hexdigest()


def cached_passages(drive, item_id, part, path, sha, ocr, cache=None):
    """file_passages, kept in the cache folder by text_key, so a build that is
    stopped and run again passes the files it finished in seconds (reading
    every PDF again took hours)."""
    if not cache:
        return file_passages(drive, item_id, part, ocr)
    hit = cache / f"{sha}.text.{text_key(drive, item_id, path, sha, ocr)[:16]}.json"
    if hit.exists():
        d = json.loads(hit.read_text(encoding="utf-8"))
        return d["title"], d["passages"]
    title, ps = file_passages(drive, item_id, part, ocr)
    tmp = hit.with_name(hit.name + ".part")
    tmp.write_text(json.dumps({"title": title, "passages": ps}), encoding="utf-8")   # ASCII: any odd character round-trips
    tmp.replace(hit)
    return title, ps


def embed(port, texts):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/embeddings",
                                 json.dumps({"input": texts, "model": "e"}).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3600) as r:
        d = json.load(r)
    return [x["embedding"] for x in sorted(d["data"], key=lambda x: x["index"])]


def embed_all(port, texts, batch=16, workers=8):
    import numpy as np
    chunks = [texts[i:i + batch] for i in range(0, len(texts), batch)]
    with cf.ThreadPoolExecutor(workers) as ex:
        parts = list(ex.map(lambda c: embed(port, c), chunks))
    v = [x for p in parts for x in p]
    return to_int8(v) if v else np.zeros((0, DIMS), np.int8)


def build(args):
    import numpy as np
    import eval_helper as ev
    drive = ev.Drive(args.drive)
    ocr = {rel: read for r in drive.rows.values() for rel, read in cl.ocr_text(r).items()}
    sums = checksums(args.drive)
    cache = Path(args.cache) if args.cache else None
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    model_sha = sha256_of(args.model)
    blocks, vectors, lines, seen = [], [], [], set()
    for item_id, part, path in guide_files(drive):
        sha = sums.get(path) or sha256_of(drive.root / path)
        if sha in seen:          # the same file twice (one book in two items): one block
            continue
        seen.add(sha)
        title, ps = cached_passages(drive, item_id, part, path, sha, ocr, cache)
        if not ps:
            continue
        texts = [f"{title}\n{p['text']}"[:CAP] for p in ps]
        # Kept by what is embedded, not only by the file: a new label, machine-read
        # text or passage size makes new vectors.
        said = hashlib.sha256("\0".join(texts).encode()).hexdigest()
        hit = cache / f"{sha}.{model_sha[:12]}.{said[:16]}.npy" if cache else None
        if hit and hit.exists():
            v = np.load(hit)
        else:
            v = embed_all(args.port, texts)
            if hit:
                np.save(hit, v)
        if len(v) != len(ps):
            raise SystemExit(f"{path}: {len(v)} vectors for {len(ps)} passages")
        blocks.append({"sha256": sha, "path": path, "passages": len(ps)})
        vectors.append(v)
        lines += ps
        print(f"  {path}: {len(ps)} passages", flush=True)
    info = {"format": FORMAT, "model": Path(args.model).name, "model_sha256": model_sha, "dims": DIMS,
            "words": WORDS, "step": STEP, "made": datetime.date.today().isoformat(), "blocks": blocks}
    write_pack(args.out, info, np.concatenate(vectors) if vectors else np.zeros((0, DIMS), np.int8), lines)
    print(f"{len(blocks)} files, {len(lines)} passages -> {args.out} (sha-256 {sha256_of(args.out)})")


def write_pack(out, info, vectors, lines):
    tmp = Path(str(out) + ".part")
    with zipfile.ZipFile(tmp, "w") as z:
        z.writestr("pack.json", json.dumps(info, indent=1), zipfile.ZIP_DEFLATED)
        z.writestr("vectors.i8", vectors.tobytes(), zipfile.ZIP_STORED)
        z.writestr("passages.jsonl", "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in lines),
                   zipfile.ZIP_DEFLATED)
    tmp.replace(out)


# ---- place (make-arc, on every drive core and up) ----------------------------

README = """SEARCH BY MEANING: THE INDEX

These files let the page "Search by meaning" find passages of the guides that
say the same thing as a question in other words. They were made once, with
the embedding model in arc/software/ai/ ({model}), on {made}, and are read by
that page only. Nothing here is needed to read the guides.

info.json         how many passages, how many numbers each, the model, the date
bits.bin          the sign of every number, 1 bit each, {bits} bytes a passage:
                  a quick first pass over every passage
vectors.i8        every passage's {dims} numbers, one signed byte each, in order:
                  the best few hundred of the first pass are scored again with them
passages/NNNN.json  the passages, {shard} a file, in the same order; each is
                  [book, subject, file on the drive, page, the passage's words]

A passage is {words} words of one page, a new one starting every {step} words.
{count} passages from {files} guide files.
"""


EMBEDDING_MODEL = f"{cl.HELPER}embedding-model_"   # the embedding model's file on a drive


def read_info(z, pack, expected_model_sha):
    """pack.json, checked: a format this script reads, made with the embedding
    model the drive holds. Raises ValueError, in plain words."""
    try:
        info = json.loads(z.read("pack.json"))
        made_with, dims = info.get("model_sha256"), int(info["dims"])
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        raise ValueError(f"{Path(pack).name} is not a meaning pack this script can read ({e})") from None
    if info.get("format") != FORMAT:
        raise ValueError(f"{Path(pack).name} is a meaning pack of format {info.get('format')}; "
                         f"this script reads format {FORMAT}")
    if not expected_model_sha:
        raise ValueError(f"no embedding model ({EMBEDDING_MODEL}...) on the drive: search by meaning needs "
                         "the model its index was made with")
    if made_with != expected_model_sha:
        raise ValueError(f"{Path(pack).name} was made with another embedding model (sha-256 "
                         f"{str(made_with)[:12]}...) than the one on the drive ({expected_model_sha[:12]}...): "
                         "its numbers would not match the questions' numbers. Use the pack made with this model")
    if dims <= 0 or dims % 8:
        raise ValueError(f"{Path(pack).name}: {dims} numbers a passage is not a size this script reads")
    info["dims"] = dims
    return info


def place(args, sums=None, expected_model_sha=None):
    """Write the drive's index and page from a pack; return the guide files
    with no block. sums: {drive path: sha-256} of the drive's files (assemble
    passes its own, as CHECKSUMS.sha256 is written after); default the drive's
    CHECKSUMS.sha256. expected_model_sha: the embedding model's sha-256;
    default args.model_sha, else the drive's own model file's, from sums.
    Raises ValueError (nothing written) for a pack it cannot read or one made
    with another model."""
    import numpy as np
    drive = Path(args.drive)
    sums = checksums(drive) if sums is None else sums
    if expected_model_sha is None:
        expected_model_sha = getattr(args, "model_sha", None) or next(
            (sha for path, sha in sorted(sums.items()) if path.startswith(EMBEDDING_MODEL)), None)
    rows = {r["id"]: r for r in cl.read_csv(args.catalog)[1]}
    subjects = {r["id"]: r["label"] for r in cl.read_csv(cl.SUBJECTS)[1]}
    on_drive = {sha: path for path, sha in sums.items()
                if path.startswith(f"{cl.ARC}/guides/") and path.endswith((".pdf", ".html"))}
    try:
        z = zipfile.ZipFile(args.pack)
    except (OSError, zipfile.BadZipFile) as e:
        raise ValueError(f"{Path(args.pack).name} is not a meaning pack this script can read ({e})") from None
    with z:
        info = read_info(z, args.pack, expected_model_sha)
        dims = info["dims"]
        try:
            V = np.frombuffer(z.read("vectors.i8"), np.int8).reshape(-1, dims)
            if len(V) != sum(b["passages"] for b in info["blocks"]):
                raise ValueError(f"{len(V)} passages' numbers for "
                                 f"{sum(b['passages'] for b in info['blocks'])} passages")
            z.getinfo("passages.jsonl")
        except (KeyError, ValueError, TypeError) as e:
            raise ValueError(f"{Path(args.pack).name} is not a whole meaning pack ({e})") from None
        lines = io.TextIOWrapper(z.open("passages.jsonl"), encoding="utf-8")
        out = drive / INDEX
        (out / "passages").mkdir(parents=True, exist_ok=True)
        keep_v, entries, placed, start = [], [], set(), 0
        for b in info["blocks"]:
            n, start = b["passages"], start + b["passages"]
            if b["sha256"] not in on_drive:
                for _ in range(n):   # not on this drive: skip its lines unparsed
                    next(lines)
                continue
            placed.add(b["sha256"])
            keep_v.append(V[start - n:start])
            here = on_drive[b["sha256"]]
            subject = here.split("/")[2] if here.count("/") >= 3 else ""
            subject = subjects.get(subject, subject)
            for _ in range(n):
                p = json.loads(next(lines))
                r = rows.get(p["item"], {})
                entries.append([r.get("label") or r.get("title", ""), subject, here, p["page"], p["text"]])
        n_shard = 0
        for n_shard, k in enumerate(range(0, len(entries), SHARD), 1):
            write_json(out / "passages" / f"{n_shard - 1:04d}.json", entries[k:k + SHARD])
        count, files = len(entries), len(placed)
    kept = np.concatenate(keep_v) if keep_v else np.zeros((0, dims), np.int8)
    (out / "vectors.i8").write_bytes(kept.tobytes())
    (out / "bits.bin").write_bytes(sign_bits(kept).tobytes())
    write_json(out / "situations.json", situations_json(rows, set(on_drive.values()), getattr(args, "frontdoor", None)))
    (drive / WWW / "index.html").write_text(page_html(), encoding="utf-8")
    write_json(out / "info.json", {"passages": count, "dims": dims, "bits_bytes": dims // 8, "shard": SHARD,
                                   "shards": n_shard, "model": info["model"], "made": info["made"]})
    (out / "README.txt").write_text(README.format(model=info["model"], made=info["made"], bits=dims // 8, dims=dims,
                                                  shard=SHARD, words=info["words"], step=info["step"],
                                                  count=count, files=files), encoding="utf-8")
    missing = sorted(p for sha, p in on_drive.items() if sha not in placed)
    print(f"Search by meaning: {count} passages from {files} guide files -> {INDEX}")
    if missing:
        print(f"NOTE: {len(missing)} guide file(s) have no search by meaning (newer than the kept index, "
              f"or no text): " + ", ".join(missing[:20]) + (" ..." if len(missing) > 20 else ""))
    return missing


# ---- the page (served by the re-ranking engine, --path arc/software/ai/www) ----

GATE = 0.036     # the re-ranker's best score under which no passage is shown (A3, owner 9 Dec 2026).
                 # It means "none of the 20 found fits", not "the library has nothing": the
                 # meaning finder also misses pages, so the message never claims the library lacks it.
EMBED_INSTRUCT = ("Instruct: Given a question, retrieve passages from practical guides and reference books "
                  "that answer it\nQuery: ")
SITUATION_SPAN = 3   # a passage counts for a first-aid situation from its checked page to 3 pages on

PAGE_SCRIPT = r"""
(function () {
  "use strict";
  var LIB = "%(library)s", EMB = "http://127.0.0.1:8644", BOOK = "%(book)s", GATE = %(gate)s;
  var INSTRUCT = %(instruct)s, FIRST = 500, DEPTH = 20, SHOW = 5;
  function byId(x) { return document.getElementById(x); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) { e.className = cls; } if (text != null) { e.textContent = text; } return e; }
  function say(t) { byId("status").textContent = t; }
  function json(r) { if (!r.ok) { throw new Error(r.url + " " + r.status); } return r.json(); }
  function post(url, body) {
    return fetch(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}).then(json);
  }
  function libUrl(path, page) {   // a guide on the drive -> its place in the full library
    return LIB + "/content/" + encodeURIComponent(BOOK) + "/" + path.replace(/^arc\//, "").split("/").map(encodeURIComponent).join("/") +
      (page ? "#page=" + page : "");
  }
  var q = (new URLSearchParams(location.search).get("q") || "").trim();
  byId("q").value = q;
  byId("words").href = LIB + "/content/" + encodeURIComponent(BOOK) + "/site/search.html" + (q ? "?q=" + encodeURIComponent(q) : "");
  if (!q) { return; }
  document.title = q + " · Search by meaning";
  say("Searching the guides by meaning. This takes about 20 seconds on most computers, longer on a slow one…");

  function best(scores, n) {   // indices of the n highest scores, highest first
    var s = scores.slice().sort();   // a typed array: sorted natively, lowest first
    var floor = s[Math.max(s.length - n, 0)], out = [], tied = [], i;
    for (i = 0; i < scores.length; i++) {   // all above the floor, then ties at it to fill up
      if (scores[i] > floor) { out.push(i); } else if (scores[i] === floor && tied.length < n) { tied.push(i); }
    }
    return out.concat(tied.slice(0, n - out.length)).sort(function (a, b) { return scores[b] - scores[a]; });
  }
  function find(bytes, pat, from) {   // first place of an ASCII pattern in bytes
    var i, k;
    outer: for (i = from; i <= bytes.length - pat.length; i++) {
      for (k = 0; k < pat.length; k++) { if (bytes[i + k] !== pat.charCodeAt(k)) { continue outer; } }
      return i;
    }
    return -1;
  }
  function ascii(bytes, a, b) { var s = "", i; for (i = a; i < b; i++) { s += String.fromCharCode(bytes[i]); } return s; }
  function rows(ids, D) {
    // The full numbers of a few hundred passages in one request: byte ranges of
    // index/vectors.i8 (the engine answers several ranges in one reply).
    var sorted = ids.slice().sort(function (a, b) { return a - b; }), spans = [], i;
    for (i = 0; i < sorted.length; i++) {
      var last = spans[spans.length - 1];
      if (last && sorted[i] === last[1] + 1) { last[1] = sorted[i]; } else { spans.push([sorted[i], sorted[i]]); }
    }
    var header = "bytes=" + spans.map(function (s) { return (s[0] * D) + "-" + ((s[1] + 1) * D - 1); }).join(",");
    return fetch("index/vectors.i8", {headers: {Range: header}}).then(function (r) {
      var type = r.headers.get("Content-Type") || "", range = r.headers.get("Content-Range") || "";
      return r.arrayBuffer().then(function (buf) {
        var bytes = new Uint8Array(buf), got = {}, m, k;
        function take(start, data) {   // data: the file's bytes from offset `start`
          for (k = 0; k + D <= data.length; k += D) {
            got[(start + k) / D] = new Int8Array(data.buffer, data.byteOffset + k, D);
          }
        }
        if (r.status === 200) { take(0, bytes); }
        else if (r.status === 206 && (m = /boundary=("?)([^";]+)\1/.exec(type))) {
          var mark = "--" + m[2], at = find(bytes, mark, 0);
          while (at >= 0) {
            var head = find(bytes, "\r\n\r\n", at);
            if (head < 0) { break; }
            var cr = /Content-Range:\s*bytes\s+(\d+)-(\d+)/i.exec(ascii(bytes, at, head));
            if (!cr) { break; }
            var a = Number(cr[1]), b = Number(cr[2]);
            take(a, bytes.subarray(head + 4, head + 4 + b - a + 1));
            at = find(bytes, mark, head + 4 + b - a + 1);
          }
        } else if (r.status === 206 && (m = /bytes\s+(\d+)-/.exec(range))) { take(Number(m[1]), bytes); }
        else { throw new Error("index/vectors.i8 " + r.status); }
        return got;
      });
    });
  }
  var info, shards = {};
  function passage(i) {
    var n = Math.floor(i / info.shard), name = "index/passages/" + ("000" + n).slice(-4) + ".json";
    if (!shards[n]) { shards[n] = fetch(name).then(json); }
    return shards[n].then(function (a) { var p = a[i %% info.shard]; return {i: i, book: p[0], subject: p[1], path: p[2], page: p[3], text: p[4]}; });
  }
  Promise.all([fetch("index/info.json").then(json), fetch("index/bits.bin").then(function (r) { if (!r.ok) { throw new Error("index/bits.bin " + r.status); } return r.arrayBuffer(); }),
               fetch("index/situations.json").then(json),
               post(EMB + "/v1/embeddings", {input: INSTRUCT + q, model: "e"})])
  .then(function (a) {
    info = a[0];
    var bits = new Uint8Array(a[1]), situations = a[2], e = a[3].data[0].embedding;
    var D = info.dims, B = info.bits_bytes, N = info.passages, s = 0, i, j, k, b;
    for (i = 0; i < D; i++) { s += e[i] * e[i]; }
    s = Math.sqrt(s) || 1;
    var qv = new Float32Array(D);
    for (i = 0; i < D; i++) { qv[i] = e[i] / s; }
    // First pass, 1 bit a number: a table of the 256 possible bytes at each place.
    var T = new Float32Array(B * 256);
    for (j = 0; j < B; j++) {
      for (b = 0; b < 256; b++) {
        var t = 0;
        for (k = 0; k < 8; k++) { t += ((b >> (7 - k)) & 1) ? qv[j * 8 + k] : -qv[j * 8 + k]; }
        T[j * 256 + b] = t;
      }
    }
    var sc = new Float32Array(N);
    for (i = 0; i < N; i++) {
      var o = i * B, u = 0;
      for (j = 0; j < B; j++) { u += T[j * 256 + bits[o + j]]; }
      sc[i] = u;
    }
    var first = best(sc, FIRST);
    return rows(first, D).then(function (got) {
      var full = new Float32Array(first.length);
      first.forEach(function (id, n) {
        var v = got[id], d = 0;
        if (!v) { full[n] = -1e9; return; }
        for (k = 0; k < D; k++) { d += v[k] * qv[k]; }
        full[n] = d;
      });
      var top = best(full, DEPTH).map(function (n) { return first[n]; });
      return Promise.all(top.map(passage));
    }).then(function (ps) {
      return post("/v1/rerank", {model: "r", query: q, documents: ps.map(function (p) { return p.book + ". " + p.text; }), top_n: ps.length})
        .then(function (j) {
          j.results.forEach(function (x) { ps[x.index].score = x.relevance_score; });
          ps.sort(function (x, y) { return y.score - x.score; });
          show(ps, situations);
        });
    });
  })
  .catch(function (err) {
    say("Search by meaning is not running, or could not read its index. Start it again: \"Start search by meaning\" " +
        "in the small Knowledge Arc window (on a Mac, \"Start search by meaning (Mac)\" in the arc folder), " +
        "or search by words instead (below). (" + err.message + ")");
  });

  function show(ps, situations) {
    var list = byId("found");
    var seen = {}, shown = [];
    ps.forEach(function (p) {   // passages overlap: one result a page
      var key = p.path + "#" + p.page;
      // The gate: a passage under it is not shown (owner, 9 Dec 2026), so when
      // even the best is under it, nothing is.
      if (seen[key] || shown.length >= SHOW || p.score < GATE) { return; }
      seen[key] = 1;
      shown.push(p);
    });
    if (!shown.length) {
      say("Search by meaning found no passage that fits your question. The library may still have it: "
          + "try other words, or the word search (below), which covers every collection.");
      return;
    }
    // A checked first-aid situation among the results: its guides go first.
    var pin = null;
    shown.some(function (p) {
      return situations.some(function (s) {
        var hit = s.match.some(function (m) { return m.path === p.path && p.page >= m.from && p.page <= m.to; });
        if (hit) { pin = s; }
        return hit;
      });
    });
    if (pin) {
      var box = el("div", "pin");
      box.appendChild(el("p", "kind", "First aid: checked pages"));
      box.appendChild(el("h3", "", pin.situation));
      var ul = el("ul");
      pin.guides.forEach(function (g) { var li = el("li"), a = el("a", "", g.label); a.href = libUrl(g.path, g.page); li.appendChild(a); ul.appendChild(li); });
      box.appendChild(ul);
      list.appendChild(box);
    }
    byId("label").hidden = false;
    var ol = el("ul", "results");
    shown.forEach(function (p) {
      var li = el("li"), a = el("a", "", p.book);
      li.appendChild(el("div", "kind", "Guide" + (p.subject ? " · " + p.subject : "") + (p.page ? " · page " + p.page : "")));
      a.href = libUrl(p.path, p.page);
      var h = el("div", "title");
      h.appendChild(a);
      li.appendChild(h);
      li.appendChild(el("div", "snip", "… " + p.text + " …"));
      ol.appendChild(li);
    });
    list.appendChild(ol);
    say("");
  }
})();
"""

PAGE_CSS = """
.label { border-left: 4px solid var(--soft); padding: .2em .9em; color: var(--soft); font-size: .92em; }
.pin { border: 2px solid #c0392b; border-radius: 18px; padding: .2em 1.2em .8em; margin: 1em 0; }
.pin .kind { font-size: .72em; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; color: #c0392b; margin: .8em 0 0; }
.pin h3 { margin: .2em 0 .4em; }
.results .title { font-weight: 700; margin: .1em 0; }
#status { font-weight: 600; }
"""


def page_html(book=None, gate=GATE):
    """The search-by-meaning page (rule 4: one inline script, which calls the
    library on 127.0.0.1:8642 and the helper's two engines, nothing else)."""
    import html as html_lib
    from arczim import BOOK
    from frontdoor import CSS, LIBRARY, LOGO, SERVED_SEARCH_CSS, THEME_SCRIPT, THEME_SWITCH
    book = book or BOOK
    script = PAGE_SCRIPT % {"library": LIBRARY, "book": book, "gate": repr(gate),
                            "instruct": json.dumps(EMBED_INSTRUCT)}
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<meta name="color-scheme" content="light dark">\n' + THEME_SCRIPT +
            f'<title>Search by meaning · Knowledge Arc</title>\n<style>\n{CSS}{SERVED_SEARCH_CSS}{PAGE_CSS}</style>\n'
            '</head>\n<body>\n'
            f'<header class="topbar"><a class="brand" href="{html_lib.escape(LIBRARY)}/"><span class="mark">{LOGO}</span>'
            f'Knowledge Arc</a>{THEME_SWITCH}</header>\n'
            '<main>\n<h1>Search by meaning</h1>\n'
            '<p>Type a question in your own words. This finds passages of the guides that say the same thing, '
            'even in other words. It does not write an answer.</p>\n'
            '<form method="get" action=""><input id="q" name="q" type="search" size="40" '
            'aria-label="Your question" placeholder="My child has the runs: what do I give him?"> '
            '<button type="submit">Search</button></form>\n'
            '<p id="status" role="status"></p>\n'
            '<p id="label" class="label" hidden>Passages from the library that come closest to your question, '
            'found by search. They are not an answer and may not fit your question: read the page they come from. '
            'For health, follow the guide.</p>\n'
            '<div id="found"></div>\n'
            '<p><a id="words" href="">Search the whole library by words</a> (every collection, instant).</p>\n'
            f'</main>\n<script>{script}</script>\n</body>\n</html>\n')


def situations_json(rows, sums, folder=None):
    """The checked first-aid situations (frontdoor/situations.csv, or that of
    folder) whose guide file is on the drive: [{situation, guides: [{label,
    path, page}], match: [{path, from, to}]}]."""
    from frontdoor import FRONTDOOR, read
    by_name = {}
    for s in read(Path(folder or FRONTDOOR) / "situations.csv"):
        r = rows.get(s["item_id"])
        if not r or cl.is_multi_file(r) or r["folder"] not in sums or not s["pdf_page"]:
            continue
        page = int(s["pdf_page"])
        entry = by_name.setdefault(s["situation"], {"situation": s["situation"], "guides": [], "match": []})
        entry["guides"].append({"label": s["label"], "path": r["folder"], "page": page})
        entry["match"].append({"path": r["folder"], "from": page, "to": page + SITUATION_SPAN})
    return list(by_name.values())


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="embed every guide page of a built drive into a pack (maintainer)")
    b.add_argument("--drive", required=True)
    b.add_argument("--port", type=int, default=8644, help="a running llama-server --embedding")
    b.add_argument("--model", required=True, help="the embedding model file that engine runs (recorded)")
    b.add_argument("--out", required=True)
    b.add_argument("--cache")
    p = sub.add_parser("place", help="write the drive's index from a pack (make-arc)")
    p.add_argument("--pack", required=True)
    p.add_argument("--drive", required=True)
    p.add_argument("--catalog", type=Path, default=cl.CATALOG)
    p.add_argument("--model-sha", help="sha-256 of the embedding model the drive's page will use "
                                       "(default: the drive's arc/software/ai/embedding-model_* file)")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        build(args)
    else:
        try:
            place(args)
        except ValueError as e:
            raise SystemExit(f"Search by meaning was not placed: {e}.")


if __name__ == "__main__":
    main()
