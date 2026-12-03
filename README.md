# cull

How much of the relevant mail does each approach find if a reviewer reads only
the top 3% of the collection?

The data is the TREC 2010 Legal Track learning task: the EDRM Enron v2 collection
(685,592 emails and attachments), the track's seed labels, and the relevance
judgments the track's assessors made. On requests **206, 201 and 202**, this
repo estimates each contender's **recall at k = 20,000** (3% of the collection)
with a 95% interval, from the track's stratified judged sample. The
estimator weights each judged document as the track does but has to estimate
ranks from the sample; NIST's own toolkit, which knows the true ranks, is run
on a full BM25 ranking as a cross-check. The
contenders so far:

- BM25 keyword search (`bm25s`), with the request text as the query;
- dense vectors (`BAAI/bge-small-en-v1.5`, cosine similarity);
- logistic regression on TF-IDF, trained only on each request's seed labels;
- a cross-encoder (`ms-marco-MiniLM-L-6-v2`) fine-tuned per request in a
  hand-written PyTorch loop, reading each document in overlapping windows;
- Claude (Sonnet 5.5) judging documents against a rubric, so far only in a
  50-document pilot on the seed set.

Contenders are compared by the paired difference of their recall on the same
bootstrap resamples. PREREGISTRATION.md records the hypotheses, the rules and
every change to them, with dates.

DESIGN.md describes what exists and how the estimate works.

**The repo ships code, not data.** The corpus contains real people's email.
Everything below downloads it to a local data directory, and nothing in the
code writes document text to logs, MLflow or results.

## Requirements

- Linux (macOS needs GNU coreutils for `sha256sum`), bash, Python 3.11, [uv](https://docs.astral.sh/uv/);
- `curl`, `gunzip` and `sha256sum`; `gcc` and `join` (coreutils) for NIST's scorer;
- about 6 GB free disk space and 16 GB of RAM for the full BM25 index;
- for the cross-encoder, a GPU: on an 8-vCPU machine it is roughly 150 hours
  (`cull crossenc-time` measures and estimates). `vertex/` builds a container
  for one GPU.

## Fetch

```bash
bash scripts/fetch.sh ~/scratch/cull-data      # default directory if omitted
```

This downloads the corpus text (`edrmv2txt-v2.tar.bz2`, 596 MB), the judgments
(`qrels.t10legallearn.gz`), the seed set (`seed.csv`) and NIST's scoring
toolkit (`dolegal10eval`, `calc1.c`, `calc2.c`), plus NIST's `readme.txt` and the
official 2010 results (`t10legallearn-results.zip`), into `<dir>/raw/`, and writes
`<dir>/SHA256SUMS`. The digests this project used (2026-12-01):

```
87ae04ed6eee7dc3902c88f0029c6996466e71887b9070605c770f7975c0c06b  edrmv2txt-v2.tar.bz2
5a170f455c3d1f3088c3505df0ca1a40934d273a7266ca08c6248b7cd84e9b66  qrels.t10legallearn.gz
a774f865e6ae392acbd68a3edd477d7a1b8665d6fd07c070f7795dab551f3c13  seed.csv
dd47d52f9f0e414f8a8eeb7e29bc5d2d2d84bff31da66717cca3dd4010015fab  dolegal10eval
3f1a9c664be90e525a849c85abe10a2fe0a5fe951e65f6a66b64ba23584f949e  calc1.c
3da3120c8684db66df73718c431d9c38591bc3ce3af8a7234e2448e45e492334  calc2.c
```

NIST's readme names the toolkit script `dolegal10`. That URL returns 404, so the
script comes from the track coordinators' mirror, where it is named
`dolegal10eval`. NIST still serves `calc1.c` and `calc2.c`, and `fetch.sh`
checks that they match the mirror's copies.

## Run

```bash
uv sync --extra dev --extra track            # add --extra dense for the vector contender
export CULL_DATA=~/scratch/cull-data

uv run python -m cull parse      # corpus tar -> corpus.parquet (~5 min)
uv run python -m cull coverage   # judged and seed ids resolved against the corpus
uv run python -m cull fakes      # perfect and random fake contenders
uv run python -m cull bm25       # full-collection BM25 + NIST toolkit cross-check
uv run python -m cull linear     # TF-IDF logistic regression on seed labels
uv run python -m cull dense      # bge-small vectors (needs --extra dense)
uv run python -m cull token-lengths  # share of docs over a 512-token cross-encoder window (needs --extra dense)
uv run python -m cull dense-chunked  # dense, scored by each document's best window (needs --extra dense)
uv run python -m cull crossenc-prep --work W     # cross-encoder job inputs (seed rows, scored ids, their text)
uv run python -m cull crossenc-run --work W      # train + score (needs --extra dense; a GPU is advised)
uv run python -m cull crossenc-report --work W --usd-per-hour R   # estimates + MLflow (R: the job machine's rate)
uv run python -m cull claude-pilot   # step-9 pilot: Claude on 50 seed documents, twice (needs --extra claude
                                     # --extra dense --extra track, the Claude Code CLI and a login;
                                     # CULL_CLAUDE_BIN names the binary)
uv run python -m cull claude-run --phase tune --round N     # Claude tuning round N on the tune split
uv run python -m cull claude-run --phase heldout --round N  # the one sealed check (only the pre-registered pick)
uv run python -m cull claude-run --phase test --round N     # the test sample; pauses at ~1,000 (exit 3) until --past-usage-check
uv run python -m cull linear-full    # linear scores for the whole collection (the hybrid's ranking)
uv run python -m cull hybrid-freeze  # freeze the hybrid's bands, before any test judgment
uv run python -m cull hybrid         # the hybrid's recall for each band
uv run python -m cull compare        # paired differences, bulk what-if, H1/H4 readings
uv run python -m cull coverage-sim   # interval coverage on simulated lakes (~30 min on 8 cores)

uv run pytest                    # unit, leakage and synthetic smoke tests
uv run pytest -m data            # step-4 pass rules on the real data (needs CULL_DATA)
```

Results go to `$CULL_DATA/results/<contender>.json`, and per-document scores go
to `$CULL_DATA/scores/`. Each scoring run is also logged to MLflow, in a SQLite
file at `~/scratch/cull/mlruns/mlflow.db` unless `MLFLOW_TRACKING_URI` is set.
`scripts/stage.sh` wraps any long command so it logs start and exit markers.

## Sources

- Requests: TREC 2009 Legal Track, Complaint J,
  <https://trec-legal.umiacs.umd.edu/topics/LT09_Complaint_J_final.pdf>.
- Collection, seed set and toolkit: <https://trec-legal.umiacs.umd.edu/>.
- Judgments: <https://trec.nist.gov/data/legal10.html>.
- Cormack, Grossman, Hedin and Oard, *Overview of the TREC 2010 Legal Track*.
