# Rows g + l: fresh clone, README followed as written

Box: Debian 12, Linux 6.1, Python 3.11.2, uv 0.13.7, git 2.39.5 (8 vCPU, 29 GB RAM). No public remote
exists yet, so the clone is from a git bundle of `main`; the README's `git clone https://github.com/thisjody/cull.git`
line itself was not exercised. uv's package cache on the box was warm (the sync took seconds); a cold
install was not timed. MLflow pointed at a fresh SQLite file via `MLFLOW_TRACKING_URI`, which the README
documents. The data directory was new and empty: `fetch.sh` downloaded everything again.

## Full walkthrough, commit 857102a (2026-12-07 20:46-21:17Z)

`src/`, `scripts/` and `uv.lock` are identical at 857102a and the tested commit 4429eb7.

| Step (README command) | Exit | Time | Did it do what the README says? |
|---|---|---|---|
| clone, checkout | 0 | 0 s | yes |
| `bash scripts/fetch.sh <fresh dir>` | 0 | 696 s | yes: all 8 files fetched; "nist calc1.c matches mirror", "nist calc2.c matches mirror"; `SHA256SUMS` written |
| digests vs README | - | - | yes: all six digests the README lists equal the fresh `SHA256SUMS` lines (edrmv2txt-v2.tar.bz2 87ae04ed..., qrels.t10legallearn.gz 5a170f45..., seed.csv a774f865..., dolegal10eval dd47d52f..., calc1.c 3f1a9c66..., calc2.c 3da3120c...). The automated `sha256sum -c` in the walk script exited 1 only because the script ran it in the data dir instead of `raw/` (a desk script error, not a README defect); compared by hand. |
| `uv sync --extra dev --extra track` | 0 | 1 s | yes |
| `uv run python -m cull parse` | 0 | 302 s | yes: 685,592 documents, 230,143 attachments, 10,940 empty (README says ~5 min) |
| `uv run python -m cull coverage` | 0 | 23 s | yes |
| `uv run python -m cull fakes` | 0 | 29 s | yes: perfect fake 1.000 on all three requests |
| `uv run python -m cull bm25` | 0 | 480 s | yes, see below. NIST's `dolegal10eval` printed gcc warnings and `gzip: cullbm25A.gz: No such file or directory` to stderr and still produced its recall for each request |
| `uv run pytest` (with `CULL_DATA` exported) | 1 | 248 s | not as the README then said: the two pre-registered rule (b) `data` tests ran and failed on 201 and 202 (by design; DESIGN.md said so, the README did not). **Doc defect, fixed in 7f0d625:** README now says the `data` tests run under plain `pytest` when `CULL_DATA` is set and that those two fail on purpose. |
| `uv run pytest -m data` | 1 | 23 s | same two failures, same fix |

BM25 recall@20k from the fresh clone and fresh download against the recorded results
(`numbers.txt`, compare.json and nist_check.json):

| Request | Fresh run | Recorded | NIST toolkit, fresh | NIST, recorded | Ours (all judged), fresh |
|---|---|---|---|---|---|
| 206 | 0.6284 | 0.628 | 0.617 | 0.617 | 0.6293 |
| 201 | 0.4940 | 0.494 | 0.498 | 0.498 | 0.4922 |
| 202 | 0.2917 | 0.292 | 0.317 | 0.317 | 0.3248 |

The intervals printed by the fresh run are also identical to the recorded ones
(206: [0.392, 0.850]; 201: [0.288, 0.697]; 202: [0.167, 0.466]).

## Test commands re-run on the tested commit 4429eb7 (same data dir)

```
test commands of 4429eb7, data dir from the walkthrough of 857102a, 2026-12-07T21:56:32Z
src, scripts and uv.lock identical to 857102a
$ CULL_DATA=<data> uv sync --extra dev --extra track
exit 0
$ CULL_DATA=<data> uv run pytest -q -rfs
exit 1
FAILED tests/test_pass_rules.py::test_b_random_fake_near_chance[201] - assert...
FAILED tests/test_pass_rules.py::test_b_random_fake_near_chance[202] - assert...
SKIPPED [1] tests/test_claude_judge.py:13: could not import 'judge_kit': No module named 'judge_kit'
SKIPPED [1] tests/test_claude_run.py:11: could not import 'judge_kit': No module named 'judge_kit'
SKIPPED [1] tests/test_crossenc.py:16: could not import 'torch': No module named 'torch'
2 failed, 67 passed, 3 skipped, 4 xfailed, 1 warning in 231.34s (0:03:51)
$ CULL_DATA=<data> uv run pytest -q -m data -rfs
exit 1
FAILED tests/test_pass_rules.py::test_b_random_fake_near_chance[201] - assert...
FAILED tests/test_pass_rules.py::test_b_random_fake_near_chance[202] - assert...
SKIPPED [1] tests/test_claude_judge.py:13: could not import 'judge_kit': No module named 'judge_kit'
SKIPPED [1] tests/test_claude_run.py:11: could not import 'judge_kit': No module named 'judge_kit'
SKIPPED [1] tests/test_crossenc.py:16: could not import 'torch': No module named 'torch'
2 failed, 10 passed, 3 skipped, 61 deselected in 23.67s
== done
```

Both commands now do what the README says: the only failures are the two rule (b) tests it names;
the three skips are the extras the README says are needed (`claude` for judge-kit, `dense` for torch).

Not walked: macOS; the clone from the public URL (none yet); linear, dense, the cross-encoder, Claude,
the hybrid and compare from the fresh clone (their result files come from the recorded runs).
