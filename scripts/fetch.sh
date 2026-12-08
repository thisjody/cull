#!/usr/bin/env bash
# Download the TREC 2010 Legal Track learning-task data and NIST's scoring toolkit.
#
#   bash scripts/fetch.sh [DATA_DIR]        (default: ~/scratch/cull-data)
#
# Downloads into DATA_DIR/raw/<file>, then exits nonzero (with those six files' digests in
# DATA_DIR/SHA256SUMS, and each failing file moved to DATA_DIR/raw/rejected/) unless the six
# files the results use match scripts/SHA256SUMS.expected (and no decompressed judgments left in
# raw/); then decompresses the verified
# judgments (always, replacing any earlier copy), writes DATA_DIR/SHA256SUMS (one line per
# file), and exits nonzero unless NIST's own calc1.c and calc2.c match the mirror's.
# Re-running skips downloads already present; delete a file to fetch it again.
# The corpus is real people's email: it stays in DATA_DIR and is never committed.
set -euo pipefail

DATA=${1:-$HOME/scratch/cull-data}
RAW="$DATA/raw"
mkdir -p "$RAW"

URLS=(
  "https://trec-legal.umiacs.umd.edu/corpora/trec/legal10/edrmv2txt-v2.tar.bz2"
  "https://trec.nist.gov/data/legal/10/qrels.t10legallearn.gz"
  "https://trec-legal.umiacs.umd.edu/corpora/trec/legal10/seed.csv"
  "https://trec.nist.gov/data/legal/10/readme.txt"
  # NIST's readme names the toolkit dolegal10 + calc1.c + calc2.c. As of 2026-12-01
  # trec.nist.gov/data/legal/10/dolegal10 returns 404, so the toolkit comes from the
  # track coordinators' mirror, where the script is named dolegal10eval.
  "https://trec-legal.umiacs.umd.edu/corpora/trec/legal10-results/dolegal10eval"
  "https://trec-legal.umiacs.umd.edu/corpora/trec/legal10-results/calc1.c"
  "https://trec-legal.umiacs.umd.edu/corpora/trec/legal10-results/calc2.c"
  "https://trec-legal.umiacs.umd.edu/corpora/trec/legal10-results/t10legallearn-results.zip"
)

for url in "${URLS[@]}"; do
  f="$RAW/$(basename "$url")"
  if [ -s "$f" ]; then
    echo "have $(basename "$f")"
    continue
  fi
  echo "get  $url"
  curl -sSfL --retry 5 --retry-delay 10 -o "$f.part" "$url"
  mv "$f.part" "$f"
done

# The six files the results depend on must match the digests this project used (README, Fetch).
EXPECTED="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/SHA256SUMS.expected"
if ! (cd "$RAW" && sha256sum --quiet --strict -c "$EXPECTED"); then
  (cd "$RAW" && sha256sum edrmv2txt-v2.tar.bz2 qrels.t10legallearn.gz seed.csv dolegal10eval calc1.c calc2.c) \
    | tee "$DATA/SHA256SUMS"
  # Each file that fails its digest leaves raw/ (to raw/rejected/), so raw/ never holds an
  # unverified file under its real name; a rerun fetches it again.
  while read -r want name; do
    [ -e "$RAW/$name" ] || continue
    if [ "$(sha256sum "$RAW/$name" | cut -d' ' -f1)" != "$want" ]; then
      mkdir -p "$RAW/rejected"
      mv -f "$RAW/$name" "$RAW/rejected/$name"
      echo "moved aside: $name -> raw/rejected/$name" >&2
    fi
  done < "$EXPECTED"
  # The decompressed judgments come only from a verified .gz: none is left beside a failed check.
  rm -f "$RAW/qrels.t10legallearn" "$RAW/qrels.t10legallearn.part"
  echo "ERROR: downloaded files do not match $EXPECTED (listed above); the failing ones are in $RAW/rejected/; run again to fetch them again, or stop" >&2
  exit 1
fi
echo "digests match SHA256SUMS.expected"

# The judgments the code reads are decompressed again on every run, from the .gz just verified,
# so a stale or edited qrels.t10legallearn never survives a rerun. Written to .part, then renamed.
gunzip -c "$RAW/qrels.t10legallearn.gz" > "$RAW/qrels.t10legallearn.part"
mv -f "$RAW/qrels.t10legallearn.part" "$RAW/qrels.t10legallearn"

(cd "$RAW" && sha256sum edrmv2txt-v2.tar.bz2 qrels.t10legallearn.gz qrels.t10legallearn \
   seed.csv readme.txt dolegal10eval calc1.c calc2.c t10legallearn-results.zip) > "$DATA/SHA256SUMS"
cat "$DATA/SHA256SUMS"

# Cross-check: NIST still serves calc1.c and calc2.c; they must match the mirror's copies.
for f in calc1.c calc2.c; do
  rm -f "$RAW/nist-$f"
  if ! curl -sSfL --retry 3 --retry-delay 5 -o "$RAW/nist-$f" "https://trec.nist.gov/data/legal/10/$f"; then
    echo "ERROR: could not fetch NIST's $f for the cross-check" >&2
    exit 1
  fi
  if cmp -s "$RAW/$f" "$RAW/nist-$f"; then
    echo "nist $f matches mirror"
  else
    echo "ERROR: nist $f DIFFERS from mirror" >&2
    exit 1
  fi
done
