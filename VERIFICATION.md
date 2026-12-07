# Verification

What was checked before this repo was shared, on which commit, what it showed,
and what was not checked. Evidence is in `verification/results/`. Everything
ran on a Linux box (Debian 12, 8 vCPU, Python 3.11.2, uv 0.13.7), not on a
laptop.

**Tested commit: `d46b13d`.** It carries the fixes from a third review round
(a blind whole-tree review of `7ed8369`, then a desk review of the fix diff),
which changed `src/`, `scripts/` and `vertex/`; `fixes.md` lists each finding,
its test shown red on the old code and green on the new, and its fix commit.
The final results were produced by earlier commits (below). `compare` and
`coverage-sim` were re-run from the saved inputs with the fixed estimator and
match the recorded result files (`recheck.txt`). Commits after `d46b13d` add
only this file and `verification/`.

## Checks

| Check | Result | Commit | Evidence |
|---|---|---|---|
| Suite, CI's extras (`dev dense track claude`), no `CULL_DATA` | PASS: 144 passed, 12 skipped, 3 xfailed (strict). The skips are the 12 `data` tests (4 pass rules x 3 requests). The xfails are the three estimator limits below. | d46b13d | `suite.txt` |
| Review fixes, each test red on the old code, then green (row k) | PASS: 9 review findings and 2 desk-review findings fixed, each with its test committed first; 19 tests red on `cd38fc0`'s code, green after; the desk-review tests red on `31c66c0`'s code, green on `d46b13d`. | 18e86c0..d46b13d | `fixes.md` |
| Faults injected, guarding tests shown red | PASS: 48 of 50 mutants red on the mutant and green on the unmodified tree, 2 equivalent (T2, K2), no survivors. The 28 earlier mutants re-targeted at the changed code, plus 22 for the new guards. | d46b13d | `fakes_red.md` |
| Property test of the estimator, 2,000 examples per property | **FAIL as planned.** The pre-written criterion included "the weighted estimate of recall is unbiased within tolerance". It failed, as first written and on a narrowed domain, and the claim was cut. The four properties that back the remaining claims pass at 2,000 examples each: exact at full judgment, R_hat unbiased, recall in [0, 1] and monotone in k, and the paired difference equal to the difference on the same resamples (now with exact ties of a rank with k included). | 31c66c0 (estimator and property tests byte-identical at d46b13d; history: 7ed8369, 857102a, 7f0d625, 4429eb7) | `property.txt` |
| Recorded results against the fixed estimator | PASS: `compare` re-run from the saved scores: 1,513 numbers, largest difference 3.3e-16 (summation order), every verdict identical. `coverage-sim` re-run: all 85 numbers identical. | 31c66c0 (estimator identical at d46b13d) | `recheck.txt` |
| Desk review of the fix diff `cd38fc0..31c66c0` (5 lenses, issues scored) | No issue at or above 80. Two lower-scored items were fixed anyway (`cull hybrid` did not check the qrels digest; the bands write did not fsync its directory, `bf7d952`). | 31c66c0 | `fixes.md` |
| Secret scan of the full history (gitleaks 8.21.2), and email-like content in every added line | PASS: 47 commits, no leaks found. No added line contains an email address; the only lines naming email header patterns are the earlier descriptions of this scan. | full history to e31c74f | `gitleaks.txt` |
| Fresh clone, README followed: fetch, parse, coverage, fakes, BM25 with NIST's toolkit | PASS on 857102a: the BM25 recall (0.628 / 0.494 / 0.292) and NIST's recall (0.617 / 0.498 / 0.317) match the recorded results to the printed digit. **Not re-run on d46b13d**: `fetch.sh` changed (it now checks the committed digests), and the new checks are tested with a fake `curl` and fake files, not against the real download. | 857102a | `walkthrough.md` |
| README and DESIGN numbers against the result files | PASS: every number in the Results section is in `numbers.txt`, generated from the result files (sha256 of each listed); the recheck shows the fixed estimator reproduces them. | 4429eb7, rechecked 31c66c0 | `numbers.txt`, `recheck.txt` |
| **Security scan (claude-security)** | **NOT RUN.** It runs from the desk session, after Jody's go. | - | - |
| **Whole-tree blind review of the ship commit** | **NOT RUN on d46b13d.** The blind whole-tree review was of `7ed8369`; its nine findings are fixed here. | - | - |

## What the checks found

- **Recall@k is not an unbiased estimate.** Estimated ranks smear documents
  across the cut, so relevance concentrated near the cut pulls the estimate
  low. Synthetic counterexamples, each a mean over stratified samples:
  - 5 relevant among 200, half judged, k = 21: 0.103 against 0.200.
  - 40 relevant packed at the cut, a quarter judged, k = 40.5: 0.909 against
    0.975.

  The coverage simulation shows the same on the real strata: "95%" intervals
  covered the truth in 64.8-93.6% of lakes for 2010-shaped rankings.
- **Exact ties of an estimated rank with k** (fixed, `33744e3`). The single
  estimate used `cumsum(w) <= k` and the paired bootstrap
  `floor((k - prev) / w)`, which disagreed by one copy at an exact tie
  (minimal case: weights 7/3, copy counts [2, 3], k = 7). Every path now
  compares through one function with k(1 + 1e-12), so exact ties count as
  inside; a test checks 3,000 random rational cases against exact arithmetic.
  Recall is clamped to [0, 1] (it could land at 1.0000000000000002).
- **Third-round review findings**, all fixed (`fixes.md`): README step order;
  `compare` now names skipped contenders; the test phase and `cull hybrid`
  refuse qrels that differ from the digest frozen with the bands; the held-out
  check refuses partly judged tuning rounds; held-out labels are written
  atomically and recoverable from the vault after a crash; auth failures stop
  the judging queue; the usage check counts only error-free judgments;
  `fetch.sh` exits nonzero on any digest mismatch or NIST cross-check failure;
  `vertex/job.yaml` states the spec that ran.
- **The recorded runs predate two of the new checks.** On the box's data
  directory, `claude-run --phase heldout` refuses until each tuning round is
  rerun (the recorded round files lack `items_without_judgment`; a rerun
  resumes from the judgments, no new calls), and `claude-run --phase test`
  refuses (the bands record lacks the qrels digest and can't be re-frozen once
  test judgments exist). Both phases had finished.
- **Earlier rounds' survivors** (paired verdict, held-out guard, H2 and H3
  readings) stay covered; see `fakes_red.md`, "Previous rounds".

## Where the README's numbers come from

The Results section is read from the recorded runs' result files
(`$CULL_DATA/results/*.json` on the box), whose sha256 values are in
`numbers.txt`. The code commit of each run, from MLflow:

- BM25, linear, dense: `d581f66` (2026-12-01). The walkthrough re-ran BM25 and
  matched.
- Dense, best window: `83b96cd`.
- Cross-encoder: `f64f332` (one Vertex GPU job).
- Claude tuning rounds 0-3: `8ed15d1`, `e490b9e`, `e61c78d`, `9639db1`.
- Held-out check: `9639db1`.
- Test-sample judging: `499dcb6`.
- `claude-scores`, `hybrid` and `compare`: `7ed8369`. `compare` recomputes
  every estimate and paired difference from the saved scores.

Pre-registration timing, from git and the run logs:
- H1-H4 were copied into PREREGISTRATION.md (`4187396`, 2026-12-02 00:29Z)
  from planning notes that are not in this repo.
- Amendment 1 says it came after the BM25, dense and linear results (those
  runs: 2026-12-01 23:34Z).
- The H2 and H3 readings were committed in `7ed8369` at 2026-12-03 18:34Z.
  That is three minutes after the test-sample judging started (18:31Z) and
  about five hours before the first test-sample recall was computed
  (`claude-scores`, 23:52Z).

## What isn't covered

- **Security scan:** not run.
- **Whole-tree blind review of `d46b13d`:** not run. The last whole-tree
  review was of `7ed8369`.
- **Unbiasedness of recall:** checked, and it fails (above). No claim of
  unbiased recall is made.
- **`fetch.sh` against the real download** was not re-run after it changed;
  its checks are tested with fake files and a fake `curl`.
- **The cross-encoder's Vertex GPU path (`vertex/`) was not re-run.** It ran
  once (2026-12-02) on the spec now in `vertex/job.yaml`, and its scores are
  the evidence. GPU arithmetic is not bit-reproducible.
- **Claude's runs were not re-run:** the tuning rounds, the held-out check and
  the 7,592 test documents. The judgments are not shipped: they hold the
  model's reasons about each document. The suite covers the code that turns
  judgments into scores, using a fake CLI.
- **Not every step was walked.** macOS was not walked. The clone came from a
  bundle; no public URL exists yet. Linear, dense, the cross-encoder, Claude,
  the hybrid and compare were not re-run from a fresh clone (compare and
  coverage-sim were re-run from the saved inputs).
- **No soak or load test.** The repo makes no claim of unattended running,
  throughput or cost.
