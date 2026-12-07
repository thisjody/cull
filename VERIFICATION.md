# Verification

What was checked before this repo was shared, on which commit, what it showed,
and what was not checked. Evidence is in `verification/results/`. Everything
ran on a Linux box (Debian 12, 8 vCPU, Python 3.11.2, uv 0.13.7), not on a
laptop.

**Tested commit: `4429eb7`.** `src/`, `scripts/` and `uv.lock` are
byte-identical to `7ed8369`, the commit whose code produced the final results.
Only the `description` line of `pyproject.toml` changed. Commits after
`4429eb7` add only this file and `verification/`, and scope `.gitignore`'s
exception for it to `.md` and `.txt` files.

## Checks

| Check | Result | Commit | Evidence |
|---|---|---|---|
| Suite, CI's extras (`dev dense track claude`), no `CULL_DATA` | PASS: 117 passed, 12 skipped, 4 xfailed (strict). The skips are the 12 `data` tests (4 pass rules x 3 requests). The xfails are the four estimator limits below. | 4429eb7 | `suite.txt` |
| Faults injected, guarding tests shown red | PASS: 27 of 28 mutants red on the mutant and green on the unmodified tree. One is equivalent (T2). 7ed8369's two new tests fail against 499dcb6's code and pass on 4429eb7. | 4429eb7 | `fakes_red.md` |
| Property test of the estimator, 2,000 examples per property | **FAIL as planned.** The planned property "the weighted estimate of recall is unbiased within tolerance" does not hold, as first written or on a narrowed domain. Four other properties pass at 2,000 examples each: exact at full judgment, R_hat unbiased, recall bounded and monotone in k, and the paired difference equal to the difference on the same resamples. | 4429eb7 (history: 7ed8369, 857102a, 7f0d625) | `property.txt` |
| Secret scan of the full history (gitleaks 8.21.2), and email-like content in every added line | PASS: no leaks found. Added lines with email headers or an Enron address: only the line in this file that names the patterns. No line contains an email address. | full history to the evidence commit | `gitleaks.txt` |
| Fresh clone, README followed: fetch, parse, coverage, fakes, BM25 with NIST's toolkit | PASS: the BM25 recall (0.628 / 0.494 / 0.292) and NIST's recall (0.617 / 0.498 / 0.317) match the recorded results to the printed digit, with identical intervals. The six downloaded digests match the README. | 857102a (src, scripts and lock identical to 4429eb7) | `walkthrough.md` |
| README test commands, fresh clone | PASS after a doc fix. The README did not say that the two pre-registered rule (b) tests fail by design, or that plain `pytest` runs them when `CULL_DATA` is set. Fixed in 7f0d625 and re-run on 4429eb7. | 4429eb7 | `walkthrough.md` |
| README and DESIGN numbers against the result files | PASS: every number in the Results section is in `numbers.txt`, which is generated from the result files (sha256 of each listed). | 4429eb7 | `numbers.txt` |
| Diff review of 7ed8369..857102a (desk-review: 5 lenses, issues scored) | No issue at or above 80. The `.gitignore` scope (50) was fixed anyway. Strict xfails now expect `AssertionError` only. | 857102a | this file |
| **Security scan (claude-security)** | **NOT RUN.** It needs the desk session and Jody's go. | - | - |
| **Whole-tree blind review of the ship commit** | **NOT RUN here.** A separate review of `src/` was in progress; it is not recorded in this file. | - | - |

## What the checks found

- **Recall@k is not an unbiased estimate.** Estimated ranks smear documents
  across the cut, so relevance concentrated near the cut pulls the estimate
  low. Synthetic counterexamples, each a mean over stratified samples:
  - 5 relevant among 200, half judged, k = 21: 0.103 against 0.200.
  - 40 relevant packed at the cut, a quarter judged, k = 40.5: 0.909 against
    0.975.

  The coverage simulation in the results shows the same thing on the real
  strata: "95%" intervals covered the truth in only 64.8-93.6% of lakes for
  2010-shaped rankings. README and DESIGN now say this.
- **Float comparison of the estimated rank with k** (`src/cull/estimator.py`,
  `_recall_sorted` line 111 and `_recall_counts` line 230). Where an estimated
  rank equals k up to rounding, the single estimate (`cumsum(w) <= k`) and the
  paired bootstrap (`floor((k - prev) / w)`) can disagree by one copy. A random
  search found 1 case in 20,000. The minimal case is two copies of a
  weight-7/3 document, then a relevant weight-7/3 document, with k = 7. It is
  pinned as a strict xfail. An exact tie at k = 20,000 with the real weights is
  not expected. Not fixed, because `src/` was frozen for an independent review.
- **Recall can exceed 1.0 by one ulp** (1.0000000000000002 in a synthetic
  case): a sum divided by a sum taken in a different order. This is cosmetic.
  The test bounds are checked to within 1e-12.
- **Mutants that survived the original tests**, each now covered by an added
  test:
  - the paired verdict taken from the point instead of the interval;
  - the test phase's held-out guard, which was hidden behind the
    frozen-bands check;
  - the H2 reading inverted;
  - the H3 reading ignoring its verdicts.

  7ed8369's own H2/H3 test ran on a synthetic lake smaller than k, where every
  contender scores 1.0.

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
- **Whole-tree blind review of the ship commit:** not recorded here.
- **Unbiasedness of recall:** checked, and it fails (above). No claim of
  unbiased recall is made.
- **The cross-encoder's Vertex GPU path (`vertex/`) was not re-run.** It ran
  once (2026-12-02), and its scores are the evidence. GPU arithmetic is not
  bit-reproducible.
- **Claude's runs were not re-run:** the tuning rounds, the held-out check and
  the 7,592 test documents. The judgments are not shipped: they hold the
  model's reasons about each document. The suite covers the code that turns
  judgments into scores, using a fake CLI.
- **Not every step was walked.** macOS was not walked. The clone came from a
  bundle; no public URL exists yet. Linear, dense, the cross-encoder, Claude,
  the hybrid and compare were not re-run from the fresh clone.
- **No soak or load test.** The repo makes no claim of unattended running,
  throughput or cost.
