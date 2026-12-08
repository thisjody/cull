# Verification

What was checked before this repo was shared, on which commit, what it showed,
and what was not checked. Evidence is in `verification/results/`. Everything
ran on a Linux box (Debian 12, 8 vCPU, Python 3.11.2, uv 0.13.7), not on a
laptop.

**Tested commit: `f7b00ef`.** It carries the fixes from a fifth review round
(a blind whole-tree review of `d4cb9ac`, four findings, all in the Claude
judging runner), which changed `src/cull/cli.py`,
`src/cull/contenders/claude_judge.py`, DESIGN and the README's test counts;
`fixes.md` (round 5) lists each finding, its test shown red on the old code
and green on the new, and its fix commit. `f7b00ef` differs from `bc8b665`
only in the README's test counts (`src/`, `scripts/`, `tests/`, the lock file
and `pyproject.toml` byte-identical), so the fault injection ran on `bc8b665`,
and the suites ran again on `f7b00ef`. The final results were produced by
earlier commits (below); the estimator has not changed since the
`recheck.txt` re-run. Commits after `f7b00ef` add only this file and
`verification/`.

## Checks

| Check | Result | Commit | Evidence |
|---|---|---|---|
| Suite, CI's extras (`dev dense track claude`), no `CULL_DATA` | PASS: 184 passed, 12 skipped, 3 xfailed (strict). The skips are the 12 `data` tests (4 pass rules x 3 requests). The xfails are the three estimator limits below. With the README's install line (`dev track`): 92 passed, 47 skipped (the 12 `data` tests and 35 needing judge-kit or torch), 3 xfailed, as the README says. | f7b00ef | `suite.txt` |
| Review fixes, each test red on the old code, then green (row k) | PASS: round 5's 4 findings fixed, each with its test committed first (`c726a36`); 10 tests red on `d4cb9ac`'s code (4 guards passed, as written), all 14 green on `bc8b665`. Round 4's 6 findings and 3 desk-review findings fixed, each with its test committed first; 13 tests red on `c7aa417`'s code (6 guards passed, as written), 1 more red on `c7aa417`'s, the 6 desk-review tests red on `4724fb4`'s; all 26 green on `f716026`. Rounds 1-3 as recorded. | c726a36..f7b00ef (round 5) | `fixes.md` |
| Faults injected, guarding tests shown red | PASS: 73 of 75 mutants red on the mutant and green on the unmodified tree, 2 equivalent (T2, K2, as before), no other survivors. Round 4's 63 re-run on the changed code, plus 12 for round 5's fixes, each red. | bc8b665 (runtime-identical to f7b00ef) | `fakes_red.md` |
| Property test of the estimator, 2,000 examples per property | **FAIL as planned.** The pre-written criterion included "the weighted estimate of recall is unbiased within tolerance". It failed, as first written and on a narrowed domain, and the claim was cut. The four properties that back the remaining claims pass at 2,000 examples each: exact at full judgment, R_hat unbiased, recall in [0, 1] and monotone in k, and the paired difference equal to the difference on the same resamples (now with exact ties of a rank with k included). | 31c66c0 (estimator and property tests byte-identical at f7b00ef; history: 7ed8369, 857102a, 7f0d625, 4429eb7) | `property.txt` |
| Recorded results against the fixed estimator | PASS: `compare` re-run from the saved scores: 1,513 numbers, largest difference 3.3e-16 (summation order), every verdict identical. `coverage-sim` re-run: all 85 numbers identical. | 31c66c0 (estimator identical at f7b00ef) | `recheck.txt` |
| Desk review of round 5's fix diff `62937f0..bc8b665` (lenses: bug scan with the attack list; history and earlier rounds' findings; code comments and DESIGN) | No finding scored 80 or more; three low-confidence items kept, with reasons (`fixes.md`, round 5). | bc8b665 | `fixes.md` |
| Desk review of the fix diff `c7aa417..4724fb4` (lenses: bug scan, history, earlier rounds' findings, comments and docs; the CLAUDE.md lens had no CLAUDE.md in this repo), and a blind read of the follow-up diff `4724fb4..f716026` | Stale README counts (fixed, `d4cb9ac`); three code items fixed with tests first (a torn tuning-results file crashed the held-out gate; any 401/403 in error text counted as auth; `fetch.sh` left a stale `SHA256SUMS` on a mismatch); docs mismatches fixed; three items kept, with reasons (`fixes.md`, round 4). The follow-up read found no regression. | 4724fb4, f716026 | `fixes.md` |
| Secret scan of the full history (gitleaks 8.21.2), and email-like content in every added line | PASS: 70 commits, no leaks found. No added line contains an email address; the only lines naming email header patterns are the earlier descriptions of this scan. | full history to 3296c40 (this file's evidence commit for f7b00ef); the commit adding `gitleaks.txt` itself not scanned | `gitleaks.txt` |
| Fresh clone, README followed: fetch, parse, coverage, fakes, BM25 with NIST's toolkit | PASS on d46b13d (2026-12-07): a fresh download (`fetch.sh` exit 0, every digest and both NIST cross-checks matching), a one-byte tamper refused, and the BM25 recall (0.628 / 0.494 / 0.292) and NIST's recall (0.617 / 0.498 / 0.317) matching the recorded results to the printed digit; every README command did what it says. **Fetch re-walked on f716026** (round 4 changed `fetch.sh`): against the existing verified download (hardlinked), exit 0, `SHA256SUMS` byte-identical to the recorded one, the qrels re-decompressed from the `.gz`; a stale decompressed qrels replaced; a tampered `seed.csv` and a tampered `.gz` refused, the bad `.gz` never decompressed. parse, coverage, fakes and BM25 not re-run on f716026 (round 4 did not change them). Round 5 changed only the Claude runner (`fetch.sh` and the walked commands unchanged); nothing was re-walked on f7b00ef. | d46b13d; fetch f716026 | `walkthrough.md` |
| README and DESIGN numbers against the result files | PASS: every number in the Results section is in `numbers.txt`, generated from the result files (sha256 of each listed); the recheck shows the fixed estimator reproduces them. | 4429eb7, rechecked 31c66c0 | `numbers.txt`, `recheck.txt` |
| **Security scan (claude-security)** | **PENDING on f7b00ef.** The desk runs it (diff scope from the last scan, or wider), after Jody's go. | - | - |
| **Whole-tree blind review of the ship commit** | **PENDING on f7b00ef.** The desk runs it. The last blind whole-tree review was of `d4cb9ac`; its four findings are fixed here. | - | - |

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
- **Fifth-round review findings**, all fixed (`fixes.md`, round 5): each
  judgment record carries the config hash, and a key counts as judged only
  under the current config, so a tuning round rerun after an edit to its
  rubric, model or effort is judged again (a tuning record without a hash
  counts as not judged; held-out and test records without one still count);
  the held-out phase exits 4 on a limit or login stop and 5 with items left;
  a nonzero CLI exit with text on stdout is classified from stdout and
  stderr; a tuning round goes in the judge-kit ledger only after its
  judgments file exists, so the held-out check sees every round the ledger
  lists.
- **Fourth-round review findings**, all fixed (`fixes.md`, round 4): the
  test phase pauses at the usage check only when the run used its call
  budget, and a limit or login stop exits 4 first; the held-out check refuses
  a tuning round started without a results file that parses, or with results
  for another config; results files are written atomically; `fetch.sh`
  decompresses the qrels again from the verified `.gz` on every run and
  writes `SHA256SUMS` on a mismatch too; 401/403 statuses and the CLI's
  failed-login words count as auth errors; the README gives the full-suite
  command and both suite counts.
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
  rerun (the recorded round files lack `items_without_judgment`, and since
  round 5 the recorded tuning judgments, which carry no config hash, are
  judged again on a rerun: new calls), and `claude-run --phase test`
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

- **Security scan of `f7b00ef`:** pending; the desk runs it.
- **Whole-tree blind review of `f7b00ef`:** pending; the desk runs it. The
  last whole-tree review was of `d4cb9ac`.
- **Unbiasedness of recall:** checked, and it fails (above). No claim of
  unbiased recall is made.
- **`fetch.sh` from an empty directory** was last walked on `d46b13d`; on
  `f716026` it was walked against the existing verified download (downloads
  skipped, every check run), not a fresh download.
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
