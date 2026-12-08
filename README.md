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
on a full BM25 ranking as a cross-check. The contenders:

- BM25 keyword search (`bm25s`), with the request text as the query;
- dense vectors (`BAAI/bge-small-en-v1.5`, cosine similarity), reading each
  document's first 512 tokens, and (a change made after the first result) its
  best window;
- logistic regression on TF-IDF, trained only on each request's seed labels;
- a cross-encoder (`ms-marco-MiniLM-L-6-v2`) fine-tuned per request in a
  hand-written PyTorch loop, reading each document in overlapping windows,
  trained with 5 seeds;
- Claude (Sonnet 5.5) alone, judging every scored document against a rubric
  tuned on part of the seed set and checked once on a sealed held-out part;
- a hybrid: the linear model ranks the whole collection and Claude re-orders a
  band of its ranks around the cut, 5% or 10% of the collection in size.

Contenders are compared by the paired difference of their recall on the same
bootstrap resamples. PREREGISTRATION.md records the hypotheses, the rules and
every change to them, with dates. DESIGN.md describes what exists and how the
estimate works. VERIFICATION.md says what was checked, on which commit, and
what was not.

**The repo ships code, not data.** The corpus contains real people's email.
Everything below downloads it to a local data directory, and nothing in the
code writes document text to logs, MLflow or results.

## Results

Recall at 20,000 documents (3% of the collection), with 95% bootstrap
intervals, from `$CULL_DATA/results/compare.json` of the run recorded in
VERIFICATION.md.

| Contender | 206 | 201 | 202 |
|---|---|---|---|
| Keyword (BM25) | 62.8% [39.2, 85.0] | 49.4% [28.8, 69.7] | 29.2% [16.7, 46.6] |
| Dense vectors, first 512 tokens | 18.3% [8.7, 35.0] | 33.4% [16.8, 57.3] | 15.9% [7.3, 28.4] |
| Dense vectors, best window (post-hoc) | 35.0% [14.7, 60.6] | 48.6% [29.5, 67.5] | 21.8% [11.4, 37.4] |
| Linear (TF-IDF + logistic regression) | 40.9% [20.8, 68.0] | 50.5% [33.5, 71.8] | 57.0% [35.8, 84.2] |
| PyTorch cross-encoder, mean of 5 training seeds | 32.4% (seeds 18.1-39.0) | 64.4% (seeds 51.4-76.7) | 49.7% (seeds 45.0-54.7) |
| PyTorch cross-encoder, first window | 45.0% [22.9, 69.1] | 56.8% [39.3, 78.7] | 40.2% [24.1, 61.9] |
| Claude alone | 57.0% [35.6, 89.1] | 60.2% [41.1, 83.0] | 79.5% [62.4, 89.9] |
| Hybrid, 5% band | 45.0% [26.4, 72.0] | 67.7% [47.9, 86.1] | 59.3% [37.8, 85.7] |
| Hybrid, 10% band | 51.0% [30.6, 80.9] | 67.6% [47.9, 86.3] | 59.5% [38.0, 87.3] |

Paired differences (percentage points, 95% interval); A beats B only when the
interval excludes 0:

- Claude alone beats linear on 206 (+16.1 [+2.7, +42.0]), the PyTorch mean on
  206 (+24.6 [+10.4, +45.2]) and BM25 on 202 (+50.3 [+22.6, +70.2]); every other
  Claude-alone pairing with those three is a tie.
- Each hybrid band ties Claude alone on all three requests. The 5% band holds
  5% of the collection and the 10% band 10%, so a full-collection run of either
  would need that share of the Claude calls Claude alone needs.
- The PyTorch mean does not beat linear on any request.
- Truncated dense vectors lose to BM25 on 206 and 202; the best-window rerun
  loses on 206 and ties on 201 and 202.

The pre-registered hypotheses (PREREGISTRATION.md): **H1 holds** (PyTorch
does not beat linear on at least 2 of 3), **H2 fails** (Claude's lead over
linear is largest on 202, not 206), **H3 holds** for both bands (as ties),
**H4 holds** (dense does not beat BM25 on at least 2 of 3).

The intervals are wide because the unpooled bulk of the collection is sampled
at about 1 in 1,100. If that bulk held as many relevant documents as its
one-sided 95% bound allows, every contender's recall would fall to between 5.7%
and 33.4% (`what_if` in `compare.json`; DESIGN.md, Amendment 1).

The intervals are also nominal. On simulated collections with the real stratum
sizes and known truth (`cull coverage-sim`, 500 lakes per cell,
`$CULL_DATA/results/coverage_sim.json`), the single-contender 95% intervals
contained the true recall in 92.6-96.0% of lakes for rankings unlike the 2010
pools, but only in 64.8-93.6% for rankings shaped like the 2010 systems (which
drew the pools), and the paired intervals in 63.0-94.0%. Read the verdicts with
that in mind. The point estimate itself is not unbiased: where relevant
documents crowd the cut it runs low (DESIGN.md, Known limits).

The estimator agrees with NIST's toolkit on the full BM25 ranking to within
0.012 recall on each request (`$CULL_DATA/results/nist_check.json`: NIST 0.617, 0.498,
0.317; ours 0.629, 0.492, 0.325 for 206, 201, 202, with every judged document
scored).

Claude alone judged all 7,592 scored test documents with no errors left, and
every reply reported `claude-sonnet-5-5` (`$CULL_DATA/results/claude_test.json`).

## Requirements

- Linux (macOS needs GNU coreutils for `sha256sum`), bash, Python 3.11, [uv](https://docs.astral.sh/uv/);
- `curl`, `gunzip` and `sha256sum`; `gcc` and `join` (coreutils) for NIST's scorer;
- about 6 GB free disk space and 16 GB of RAM for the full BM25 index;
- for the cross-encoder, a GPU: on an 8-vCPU machine it is roughly 150 hours
  (`cull crossenc-time` measures and estimates). `vertex/` builds a container
  for one GPU.

## Fetch

```bash
git clone https://github.com/thisjody/cull.git && cd cull
bash scripts/fetch.sh ~/scratch/cull-data      # default directory if omitted
```

This downloads the corpus text (`edrmv2txt-v2.tar.bz2`, 596 MB), the judgments
(`qrels.t10legallearn.gz`), the seed set (`seed.csv`) and NIST's scoring
toolkit (`dolegal10eval`, `calc1.c`, `calc2.c`), plus NIST's `readme.txt` and the
official 2010 results (`t10legallearn-results.zip`), into `<dir>/raw/`, and writes
`<dir>/SHA256SUMS`. It exits nonzero unless these six files match the digests this
project used (2026-12-01), which are committed in `scripts/SHA256SUMS.expected`;
a file that fails is moved to `<dir>/raw/rejected/`, so a rerun fetches it again.
`cull bm25` checks NIST's three toolkit files against the same digests before it
runs them:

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
`dolegal10eval`. NIST still serves `calc1.c` and `calc2.c`; `fetch.sh` fetches
them from NIST and exits nonzero if that fetch fails or either differs from the
mirror's copy. A rerun skips downloads already present but always decompresses
`qrels.t10legallearn` again from the verified `.gz`.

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
uv run python -m cull claude-pilot   # step-9 pilot: Claude on 50 seed documents, twice (needs --extra dev
                                     # --extra claude --extra dense --extra track, the Claude Code CLI and a login;
                                     # CULL_CLAUDE_BIN names the binary)
uv run python -m cull claude-run --phase tune --round N     # Claude tuning round N on the tune split
uv run python -m cull claude-run --phase heldout --round N  # the one sealed check (only the pre-registered pick)
uv run python -m cull hybrid-freeze  # freeze the hybrid's bands and the qrels digest, before any test judgment
uv run python -m cull claude-run --phase test --round N     # the test sample; pauses (exit 3) once a run has made ~1,000 calls, until --past-usage-check
uv run python -m cull linear-full    # linear scores for the whole collection (the hybrid's ranking)
uv run python -m cull claude-scores  # Claude alone: scores and recall from the test judgments
uv run python -m cull hybrid         # the hybrid's recall for each band
uv run python -m cull compare        # paired differences, bulk what-if, H1-H4 readings (names any contender
                                     # with no saved scores on stderr, and skips it)
uv run python -m cull coverage-sim   # interval coverage on simulated lakes (~30 min on 8 cores)

uv run pytest                    # unit, leakage, property and synthetic smoke tests
uv run pytest -m data            # step-4 pass rules on the real data (needs CULL_DATA)
```

With the `uv sync` above, `uv run pytest` (no `CULL_DATA`) runs 137 passed, 47
skipped, 3 xfailed: the skips are the 12 `data` tests and 35 that need extras
not installed. To run every test, as CI does:
`uv sync --extra dev --extra dense --extra track --extra claude && uv run pytest`
(229 passed, 12 skipped, 3 xfailed without `CULL_DATA`).

The `data` tests run whenever `CULL_DATA` is set (so `uv run pytest` runs them
too after the `export` above) and skip themselves otherwise. Two of them fail,
and are kept failing on purpose: pass rule (b), written before any run, says
the random fake's interval contains chance, and on 201 and 202 it does not
(PREREGISTRATION.md, "The rule (b) story"; `test_b2` is the post-hoc rule).

The tests for the cross-encoder, MLflow and the Claude driver skip themselves
unless their extras are installed; CI installs all of them (`.github/workflows/ci.yml`).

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

## License

MIT (LICENSE). The data is not part of this repo and keeps its own terms.
