# Rows g + l: fresh clone, README followed as written

Box: specter-lid, Debian 12, Linux 6.1, Python 3.11.2, uv 0.13.7, git 2.39.5 (8 vCPU, 29 GB RAM). No public
remote exists yet, so the clone is from a git bundle of `main`, checked out at d46b13d; the README's
`git clone https://github.com/thisjody/cull.git` line itself was not exercised. uv's package cache on the box
was warm (the sync took seconds); a cold install was not timed. MLflow pointed at a fresh SQLite file via
`MLFLOW_TRACKING_URI`, which the README documents. The data directory did not exist before the run:
`fetch.sh` downloaded everything again.

## Final walk on the ship code, commit 8aadef3 (2026-12-08 06:22-07:08Z)

Fresh clone of 8aadef3 from a bundle of every ref (runtime-identical to c25424f), on specter-lid, job
`job-cull-final` (a system unit). The README followed as written: `uv sync --extra dev --extra track`,
then `scripts/fetch.sh` into a data directory that did not exist (a fresh download), then parse,
coverage, fakes and bm25 with `CULL_DATA` and a fresh SQLite `MLFLOW_TRACKING_URI`.

| Step | Exit | Did it do what the README says? |
|---|---|---|
| `uv sync --extra dev --extra track` | 0 | yes |
| `bash scripts/fetch.sh <new dir>` | 0 | yes: every file downloaded, "digests match SHA256SUMS.expected", NIST calc1.c and calc2.c match the mirror |
| same, on a copy with one byte appended to `seed.csv` | 1 | yes: `seed.csv` moved to `raw/rejected/`, the ERROR line |
| `cull parse` | 0 | yes |
| `cull coverage` | 0 | yes |
| `cull fakes` | 0 | yes |
| `cull bm25` | 0 | yes: BM25 recall@20k 0.628 / 0.494 / 0.292 and NIST's toolkit 0.617 / 0.498 / 0.317 (206 / 201 / 202), identical to the recorded results; nothing named calc1, calc2, pre, joined or summary in `/tmp` afterwards |
| property tests, `--hypothesis-profile=gate --hypothesis-seed=0` | 0 | 5 passed, 3 xfailed (strict), 2,000 examples per property |
| suite, CI extras, no `CULL_DATA` | 0 | 249 passed, 12 skipped, 3 xfailed |

No output of these steps contains email text (checked for addresses and the corpus name).
History secret scan of the same bundle: gitleaks 8.21.2, 96 commits, no leaks.

## BM25 + NIST and fetch re-walk, commit b432532 (2026-12-08 02:52-03:01Z)

Round 6 changed how NIST's toolkit runs (digests checked first; a copy whose `/tmp/` paths point at a
private scratch dir; a minimal environment) and `fetch.sh`'s failure branch, so those two steps were
walked again on `b432532` (`git archive`, every tracked file checked against git by sha256 on the box;
runtime-identical to `5c62af9`). Both ran against the existing verified download
(`~/scratch/cull-data`, fetched 2026-12-01), hardlinked into scratch data dirs so the original files
were never written; MLflow pointed at a scratch SQLite file. Runner: `job.sh` (desk scratch), job
`job-cull-fix6-b432532` on specter-lid.

| Step | Exit | Did it do what the README says? |
|---|---|---|
| `uv run python -m cull bm25` | 0 | yes: index over 685,592 documents (412 s); NIST's toolkit ran (the same gcc warnings and `gzip: cullbm25A.gz: No such file or directory` on stderr as before) and printed its recall for each request; no `scratch-*` dir left in `nist/`; no `calc1`, `calc2`, `pre`, `joined` or `summary` written to `/tmp` during the run |
| results against the recorded files | - | `nist_recall_at_20k`, `nist_n_ranked` and `nist_r_total` identical for all three requests; our estimates differ from the recorded ones by at most 1.1e-16 (9 of the 104 values in the two files, summation order; the estimator changed after the recorded run, see `recheck.txt`) |
| `bash scripts/fetch.sh <dir>` on the verified download | 0 | yes: "digests match SHA256SUMS.expected", both NIST cross-checks match; `SHA256SUMS` byte-identical to the recorded one |
| same, with one byte of `seed.csv` changed (a new file, never the hardlinked original) | 1 | yes: `seed.csv: FAILED`, "moved aside: seed.csv -> raw/rejected/seed.csv", the ERROR line; `raw/seed.csv` absent, `raw/rejected/` holds only `seed.csv`; no decompressed `qrels.t10legallearn` left in `raw/`; the other five verified files still in `raw/` |
| same, run again | 0 | yes: `seed.csv` fetched again ("get ..."), every check passes, `SHA256SUMS` byte-identical to the recorded one |
| the original download afterwards | - | untouched: `sha256sum -c` against its own `SHA256SUMS` passes (9 files) |

| Request | BM25 recall@20k, re-run | Recorded | NIST toolkit, re-run | NIST, recorded |
|---|---|---|---|---|
| 206 | 0.6284 | 0.628 | 0.617 | 0.617 |
| 201 | 0.4940 | 0.494 | 0.498 | 0.498 |
| 202 | 0.2917 | 0.292 | 0.317 | 0.317 |

parse, coverage and fakes were not re-run (round 6 did not change them).

## Fetch re-walk, commit f716026 (2026-12-08 00:08-00:10Z)

Round 4 changed `fetch.sh` (it verifies the six digests first, then always decompresses
`qrels.t10legallearn` again from the verified `.gz`, and writes `SHA256SUMS` on a mismatch too), so
the fetch step was walked again on `f716026` (`git archive`, on specter-lid). It ran against the
existing verified download (`~/scratch/cull-data/raw`, fetched 2026-12-01), hardlinked into a
scratch data dir so the original files were never written; NIST's `calc1.c`/`calc2.c` were fetched
live. Runner: `fetchwalk.sh` (desk scratch). Output, digests omitted:

| Step | Exit | Did it do what the README says? |
|---|---|---|
| `bash scripts/fetch.sh <dir>` on the verified download | 0 | yes: "have" for each file, "digests match SHA256SUMS.expected", "nist calc1.c matches mirror", "nist calc2.c matches mirror"; the new `SHA256SUMS` is byte-identical to the recorded download's; `qrels.t10legallearn` was rewritten from the `.gz` (new inode; the original file untouched); no `.part` file left |
| same, after replacing `qrels.t10legallearn` with a stale 6-byte file | 0 | yes: the decompressed file's sha256 equals the recorded `SHA256SUMS` line again |
| same, with one byte of `seed.csv` changed (a private copy) | 1 | yes: `seed.csv: FAILED`, "ERROR: downloaded files do not match .../SHA256SUMS.expected" |
| same, with one byte of `qrels.t10legallearn.gz` changed (a private copy) | 1 | yes: `qrels.t10legallearn.gz: FAILED`, the same ERROR; the decompressed qrels unchanged (the bad `.gz` was never decompressed); `SHA256SUMS` holds the six files' digests |
| the original download afterwards | - | untouched: `sha256sum -c` against its own `SHA256SUMS` passes |

The suites on the box (CULL_DATA unset), on f716026 and again on d4cb9ac (which adds only the README's counts), with the same counts both times (`suite.txt`):

```
$ uv sync --extra dev --extra track; uv run pytest
88 passed, 37 skipped, 3 xfailed      (12 data tests; 25 that need judge-kit or torch)
$ uv sync --extra dev --extra dense --extra track --extra claude; uv run pytest
170 passed, 12 skipped, 3 xfailed
```

The README states both counts. The other walkthrough steps (parse, coverage, fakes, BM25 against
NIST's toolkit) were not re-run: round 4 did not change them.

## Full walkthrough, commit d46b13d (2026-12-07 23:26-23:57Z)

`d46b13d` is the tested commit in VERIFICATION.md. Since the last walkthrough (857102a) `fetch.sh` changed:
it now exits nonzero unless the six files match `scripts/SHA256SUMS.expected` and NIST's `calc1.c`/`calc2.c`
fetch and match the mirror.

| Step (README command) | Exit | Time | Did it do what the README says? |
|---|---|---|---|
| clone (bundle), `git checkout d46b13d` | 0 | 1 s | yes |
| `bash scripts/fetch.sh <fresh dir>` | 0 | 33 s | yes: all 8 files fetched, `SHA256SUMS` written and printed, "digests match SHA256SUMS.expected", "nist calc1.c matches mirror", "nist calc2.c matches mirror" |
| digests vs README | - | - | yes: `sha256sum --strict -c scripts/SHA256SUMS.expected` in `raw/` exits 0 (all six OK), and the six digests the README lists equal the committed file and the fresh `SHA256SUMS` lines (edrmv2txt-v2.tar.bz2 87ae04ed..., qrels.t10legallearn.gz 5a170f45..., seed.csv a774f865..., dolegal10eval dd47d52f..., calc1.c 3f1a9c66..., calc2.c 3da3120c...) |
| `fetch.sh` on a tampered copy | 1 | 11 s | yes: the raw files copied to a scratch data dir, one byte of `seed.csv` changed, `fetch.sh` re-run on it ("have" for every file, so only its verify step does work): `seed.csv: FAILED`, "ERROR: downloaded files do not match .../SHA256SUMS.expected", exit 1 |
| `uv sync --extra dev --extra track` | 0 | 13 s | yes |
| `uv run pytest` (before the `export`, so no `CULL_DATA`) | 0 | 227 s | yes: 71 passed, 28 skipped, 3 xfailed. Skips: the 12 `data` tests (no `CULL_DATA`), and 16 tests needing extras this sync does not install (15 judge-kit: `claude`; 1 torch: `dense`), as the README says |
| `uv run python -m cull parse` | 0 | 312 s | yes: 685,592 documents, 230,143 attachments, 10,940 empty (README says ~5 min) |
| `uv run python -m cull coverage` | 0 | 23 s | yes: every judged and seed id resolves in the corpus (0 missing on each request) |
| `uv run python -m cull fakes` | 0 | 25 s | yes: perfect fake 1.000 on all three requests |
| `uv run python -m cull bm25` | 0 | 475 s | yes, see below. As before, NIST's `dolegal10eval` printed gcc warnings and `gzip: cullbm25A.gz: No such file or directory` to stderr and still produced its recall for each request |
| `uv run pytest` (with `CULL_DATA` exported) | 1 | 218 s | yes, as the README says: 2 failed, 81 passed, 16 skipped, 3 xfailed; the only failures are the two pre-registered rule (b) tests on 201 and 202 that the README says fail on purpose |
| `uv run pytest -m data` | 1 | 24 s | yes: same two failures, 10 passed, 3 skipped (extras), 87 deselected |

BM25 recall@20k from the fresh clone and fresh download against the recorded results
(`numbers.txt`, compare.json and nist_check.json):

| Request | Fresh run | Recorded | NIST toolkit, fresh | NIST, recorded | Ours (all judged), fresh |
|---|---|---|---|---|---|
| 206 | 0.6284 | 0.628 | 0.617 | 0.617 | 0.6293 |
| 201 | 0.4940 | 0.494 | 0.498 | 0.498 | 0.4922 |
| 202 | 0.2917 | 0.292 | 0.317 | 0.317 | 0.3248 |

The intervals printed by the fresh run are also identical to the recorded ones
(206: [0.392, 0.850]; 201: [0.288, 0.697]; 202: [0.167, 0.466]).

## Suite with CI's extras, same fresh clone (no `CULL_DATA`)

The README says CI installs all extras (`.github/workflows/ci.yml`). In the same clone:

```
$ uv sync --extra dev --extra dense --extra track --extra claude
exit 0
$ uv run pytest -q -rfsx          (CULL_DATA unset)
SKIPPED [12] tests/test_pass_rules.py: CULL_DATA with downloaded judgments not available
XFAIL test_known_limit_budget_below_one_weight, test_known_limit_relevant_documents_packed_at_the_cut,
      test_known_limit_few_relevant_near_the_cut
144 passed, 12 skipped, 3 xfailed, 1 warning in 352.68s
exit 0
```

This equals `suite.txt` (144 passed, 12 skipped, 3 xfailed).

No README command failed as written; no README change was needed.

Not walked: macOS; the clone from the public URL (none yet); linear, dense, the cross-encoder, Claude,
the hybrid and compare from the fresh clone (their result files come from the recorded runs).
