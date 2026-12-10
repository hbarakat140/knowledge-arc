#!/bin/sh
# Knowledge Arc: search by meaning, on a Mac or Linux (core and up).
# On the drive this file is arc/start-search-by-meaning.sh. Mac: double-click
# "arc/Start search by meaning (Mac).command", which runs this file. Linux:
# run `sh arc/start-search-by-meaning.sh` from the drive.
# It works from inside arc/, so its paths have no arc/ prefix.
#
# Open the library first ("1 Open Knowledge Arc"): the results open in it.
# This starts two engines from this drive (llama-server, only this computer
# can reach them): the re-ranker, which also serves the search-by-meaning page
# (software/ai/www) on 127.0.0.1:8643, and the engine that turns the question
# into numbers on 127.0.0.1:8644. When both answer, the page opens in the web
# browser. Closing this window stops them. (Windows: the small Knowledge Arc
# window has a button for this.) See docs/ai-helper.md section 4.
# NOT YET TESTED on a Mac or on Linux (10 Dec 2026).

cd "$(dirname "$0")" || exit 1
RERANK_PORT=8643
EMBED_PORT=8644
URL="http://127.0.0.1:$RERANK_PORT/"   # exactly this: the embedding engine answers only this page
LIBRARY="http://127.0.0.1:8642/"

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  LLAMA=software/mac/llama-arm64/llama-server ;;
  Darwin-*)      LLAMA=software/mac/llama-x64/llama-server ;;
  Linux-x86_64)  LLAMA=software/linux/llama/llama-server ;;
  *)             LLAMA="" ;;
esac

echo
echo "  KNOWLEDGE ARC: SEARCH BY MEANING"
echo "  ================================"
echo

if [ -z "$LLAMA" ] || [ ! -f "$LLAMA" ]; then
  echo "  There is no search-by-meaning program on this drive for this computer ($(uname -sm))."
  echo "  Everything else works: use Search in the library."
  exit 1
fi
RERANK=""
EMBED=""
for f in software/ai/reranking-model_*.gguf; do [ -f "$f" ] && RERANK=$f && break; done
for f in software/ai/embedding-model_*.gguf; do [ -f "$f" ] && EMBED=$f && break; done
if [ -z "$RERANK" ] || [ -z "$EMBED" ] || [ ! -f software/ai/www/index.html ]; then
  echo "  Search by meaning is not set up on this drive."
  echo "  Everything else works: use Search in the library."
  exit 1
fi

# At least 8 GB of memory (7,150 MB: every "8 GB" computer passes).
if [ "$(uname -s)" = Darwin ]; then
  MB=$(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1048576 ))
  CPUS=$(sysctl -n hw.ncpu 2>/dev/null || echo 4)
else
  MB=$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo 2>/dev/null)
  CPUS=$(nproc 2>/dev/null || echo 4)
fi
if [ -n "$MB" ] && [ "$MB" -gt 0 ] && [ "$MB" -lt 7150 ]; then
  echo "  This computer is too small for search by meaning: it has $MB MB of"
  echo "  memory, and it needs 8 GB. Everything else works: use Search."
  exit 1
fi
# Four threads at most (measured: about 18 s for a question); fewer on a smaller processor.
THREADS=4
[ "$CPUS" -lt 4 ] 2>/dev/null && THREADS=$CPUS

HAVE_CURL=""
command -v curl >/dev/null 2>&1 && HAVE_CURL=1
if [ -n "$HAVE_CURL" ]; then
  for p in "$RERANK_PORT" "$EMBED_PORT"; do
    if curl -s -m 1 -o /dev/null "http://127.0.0.1:$p/" 2>/dev/null; then
      echo "  Another program on this computer is already using an address search by"
      echo "  meaning needs (127.0.0.1:$p). If search by meaning is open in another"
      echo "  window, use that one. Otherwise close the program, or restart the"
      echo "  computer, and try again."
      exit 1
    fi
  done
  if ! curl -s -m 1 -o /dev/null "$LIBRARY" 2>/dev/null; then
    echo "  NOTE: the library is not open. Search by meaning works without it, but"
    echo "  its results open in the library: double-click \"1 Open Knowledge Arc\""
    echo "  at the top of the drive too."
    echo
  fi
fi

LOG="${TMPDIR:-/tmp}/knowledge-arc"
# -ngl 0: the processor only, as the gate was measured. Both engines listen on
# this computer only; --cors-origins lets only the page use them.
# The re-ranker serves the page (--path). Not --no-ui: it turns --path off.
"$LLAMA" -m "$RERANK" --reranking -c 8192 -b 8192 -ub 8192 -np 1 -t "$THREADS" --cache-ram 0 -ngl 0 \
  --host 127.0.0.1 --path "$PWD/software/ai/www" --port "$RERANK_PORT" --cors-origins localhost \
  >"$LOG-reranker.log" 2>&1 &
RPID=$!
"$LLAMA" -m "$EMBED" --embedding -c 2048 -np 1 -t "$THREADS" --cache-ram 0 -ngl 0 \
  --host 127.0.0.1 --no-ui --port "$EMBED_PORT" --cors-origins "http://127.0.0.1:$RERANK_PORT" \
  >"$LOG-embedding.log" 2>&1 &
EPID=$!
trap 'kill "$RPID" "$EPID" 2>/dev/null' EXIT INT TERM HUP

echo "  Warming up... This takes about 10 seconds, longer from a slow drive."
echo "  KEEP THIS WINDOW OPEN while you search. Closing it stops search by meaning."
echo

# Until both engines answer /health (200 once the model is loaded). Without
# curl (some Linux systems), give them 30 seconds.
ready=""
if [ -n "$HAVE_CURL" ]; then
  i=0
  while [ "$i" -lt 600 ]; do
    if curl -s -f -m 1 -o /dev/null "http://127.0.0.1:$RERANK_PORT/health" 2>/dev/null &&
       curl -s -f -m 1 -o /dev/null "http://127.0.0.1:$EMBED_PORT/health" 2>/dev/null; then
      ready=1
      break
    fi
    if ! kill -0 "$RPID" 2>/dev/null || ! kill -0 "$EPID" 2>/dev/null; then
      break
    fi
    [ "$i" -eq 60 ] && echo "  Still warming up: a slow drive can take a few minutes."
    sleep 1
    i=$((i + 1))
  done
else
  sleep 30
  kill -0 "$RPID" 2>/dev/null && kill -0 "$EPID" 2>/dev/null && ready=1
fi

if [ -z "$ready" ]; then
  echo "  Search by meaning did not start. Everything else works: use Search."
  echo "  Details for a helper: $LOG-reranker.log and $LOG-embedding.log"
  exit 1
fi

echo "  Search by meaning is ready. Your web browser will open it by itself;"
echo "  if not, type this address in it: $URL"
echo
if [ "$(uname -s)" = Darwin ]; then
  open "$URL"
else
  xdg-open "$URL" >/dev/null 2>&1 || echo "  Open $URL in the web browser."
fi

wait
echo
echo "  Search by meaning has stopped. Details: $LOG-reranker.log and $LOG-embedding.log"
