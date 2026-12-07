# Row a: faithful fakes, each critical test shown RED with its fault injected

Tested commit `4429eb7`. Each fault was injected into a copy of the tree on the box (never committed);
the guarding tests ran against the copy (imported from the copy's `src/`, checked per mutant),
then against the unmodified tree. Runner: `mutants.py` + `mutants_final.py` (desk scratch, not shipped).

RED->GREEN = at least one guarding test failed on the mutant and all passed on the unmodified tree.

| Guard | Mutant (injected fault) | Guarding tests | Result | On the mutant | Unmodified |
|---|---|---|---|---|---|
| weighted estimator | `E1-unweighted-sample` in `src/cull/estimator.py` | test_sample_keeps_judged_minus_excluded<br>test_recall_hand_computed | RED->GREEN | 2 failed in 2.10s / FAILED tests/test_estimator.py::test_sample_keeps_judged_minus_excluded - ass...; FAILED tests/test_estimator.py::test_recall_hand_computed - assert 0.5 == 0.1. | 2 passed in 0.76s |
| weighted estimator | `E2-rank-by-count-not-weight` in `src/cull/estimator.py` | test_recall_hand_computed<br>test_ties_broken_by_docid | RED->GREEN | 1 failed, 1 passed in 0.91s / FAILED tests/test_estimator.py::test_recall_hand_computed - assert 1.0 == 0.1... | 2 passed in 0.70s |
| weighted estimator | `E3-ties-by-docid-descending` in `src/cull/estimator.py` | test_ties_broken_by_docid | RED->GREEN | 1 failed in 0.76s / FAILED tests/test_estimator.py::test_ties_broken_by_docid - assert 0.0 == 0.1... | 1 passed in 0.52s |
| weighted estimator | `E4-weights-over-all-rows` in `src/cull/estimator.py` | test_weights_are_rows_over_judged<br>test_sample_keeps_judged_minus_excluded | RED->GREEN | 2 failed in 0.61s / FAILED tests/test_estimator.py::test_weights_are_rows_over_judged - assert {1...; FAILED tests/test_estimator.py::test_sample_keeps_judged_minus_excluded - ass. | 2 passed in 0.48s |
| paired bootstrap | `P1-independent-resamples-per-side` in `src/cull/estimator.py` | test_paired_identical_contenders_is_exact_zero_tie<br>test_paired_interval_narrower_than_overlap_rule | RED->GREEN | 1 failed, 1 passed in 1.33s / FAILED tests/test_paired.py::test_paired_interval_narrower_than_overlap_rule | 2 passed in 0.99s |
| paired bootstrap | `P2-copy-count-off-by-one` in `src/cull/estimator.py` | test_counts_recall_equals_expanded_resample | RED->GREEN | 1 failed in 0.78s / FAILED tests/test_paired.py::test_counts_recall_equals_expanded_resample - as... | 1 passed in 0.54s |
| paired bootstrap | `P3-verdict-ignores-interval` in `src/cull/estimator.py` | test_paired_perfect_beats_inverted<br>test_paired_interval_narrower_than_overlap_rule<br>test_paired_identical_contenders_is_exact_zero_tie<br>test_paired_verdict_comes_from_the_interval_not_the_point<br>test_paired_difference_is_the_difference_on_identical_resamples | RED->GREEN | 2 failed, 3 passed in 9.63s / FAILED tests/test_paired.py::test_paired_verdict_comes_from_the_interval_not_the_point; FAILED tests/test_property_estimator.py::test_paired_difference_is_the_d | 5 passed in 4.57s |
| seed-doc leakage guard | `L1-scored-set-keeps-seed-docs` in `src/cull/estimator.py` | test_seed_docs_never_in_scored_set<br>test_sample_keeps_judged_minus_excluded | RED->GREEN | 2 failed in 15.53s / FAILED tests/test_leakage.py::test_seed_docs_never_in_scored_set - AssertionE...; FAILED tests/test_estimator.py::test_sample_keeps_judged_minus_excluded - Ass. | 2 passed in 2.76s |
| seed-doc leakage guard | `L2-fit-accepts-non-seed-ids` in `src/cull/contenders/linear.py` | test_fit_refuses_non_seed_ids | RED->GREEN | 1 failed in 3.28s / FAILED tests/test_leakage.py::test_fit_refuses_non_seed_ids - ValueError: emp... | 1 passed in 2.11s |
| hybrid band reorder | `H1-band-ignores-likelihood` in `src/cull/hybrid.py` | test_hybrid_scores_restrict_the_full_hybrid_ranking | RED->GREEN | 1 failed in 0.86s / FAILED tests/test_hybrid.py::test_hybrid_scores_restrict_the_full_hybrid_ranking | 1 passed in 1.01s |
| hybrid band reorder | `H2-band-ties-inverted` in `src/cull/hybrid.py` | test_hybrid_scores_restrict_the_full_hybrid_ranking | RED->GREEN | 1 failed in 1.15s / FAILED tests/test_hybrid.py::test_hybrid_scores_restrict_the_full_hybrid_ranking | 1 passed in 1.02s |
| hybrid band reorder | `H3-band-edge-exclusive` in `src/cull/hybrid.py` | test_hybrid_scores_restrict_the_full_hybrid_ranking | RED->GREEN | 1 failed in 0.84s / FAILED tests/test_hybrid.py::test_hybrid_scores_restrict_the_full_hybrid_ranking | 1 passed in 1.07s |
| hybrid band reorder | `H4-seed-docs-in-linear-ranking` in `src/cull/hybrid.py` | test_seed_documents_are_left_out_of_the_linear_ranking | RED->GREEN | 1 failed in 0.63s / FAILED tests/test_hybrid.py::test_seed_documents_are_left_out_of_the_linear_ranking | 1 passed in 0.63s |
| judgment append / torn-line recovery | `J1-no-newline-after-torn-line` in `src/cull/contenders/claude_judge.py` | test_append_after_a_torn_line_keeps_the_new_record | RED->GREEN | 1 failed in 0.77s / FAILED tests/test_claude_judge.py::test_append_after_a_torn_line_keeps_the_new_record | 1 passed in 0.52s |
| judgment append / torn-line recovery | `J2-load-chokes-on-torn-line` in `src/cull/contenders/claude_judge.py` | test_load_judgments_skips_a_torn_last_line<br>test_append_after_a_torn_line_keeps_the_new_record | RED->GREEN | 2 failed in 0.83s / FAILED tests/test_claude_judge.py::test_load_judgments_skips_a_torn_last_line; FAILED tests/test_claude_judge.py::test_append_after_a_torn_line_keeps_the_new_re | 2 passed in 0.79s |
| judgment append / torn-line recovery | `J3-no-fsync` in `src/cull/contenders/claude_judge.py` | test_judgments_are_fsynced_as_they_land | RED->GREEN | 1 failed in 0.85s / FAILED tests/test_claude_judge.py::test_judgments_are_fsynced_as_they_land - ... | 1 passed in 0.59s |
| judgment append / torn-line recovery | `J4-resume-redoes-done-keys` in `src/cull/contenders/claude_judge.py` | test_judge_many_appends_fsyncs_and_resumes | RED->GREEN | 1 failed in 0.94s / FAILED tests/test_claude_judge.py::test_judge_many_appends_fsyncs_and_resumes | 1 passed in 0.60s |
| test-phase hash refusal | `T1-test-phase-skips-frozen-bands-check` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | RED->GREEN | 1 failed, 1 warning in 12.25s / FAILED tests/test_claude_run.py::test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | 1 passed, 1 warning in 13.01s |
| test-phase hash refusal | `T2-test-run-does-not-hash-bands` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | EQUIVALENT | 1 passed, 1 warning in 14.01s (equivalent mutant: `scoring_run` also tags `sha256.hybrid_bands`, because the test phase passes the bands file as an input (`cli.py`, the `inputs` line of `cmd_claude_run`); removing that input is mutant T3, which goes red) | 1 passed, 1 warning in 13.04s |
| test-phase hash refusal | `T3-test-run-does-not-hash-qrels` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | RED->GREEN | 1 failed, 1 warning in 11.82s / FAILED tests/test_claude_run.py::test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | 1 passed, 1 warning in 13.38s |
| test-phase hash refusal | `T4-frozen-config-not-rechecked` in `src/cull/hybrid.py` | test_freeze_writes_once_and_checks | RED->GREEN | 1 failed in 0.63s / FAILED tests/test_hybrid.py::test_freeze_writes_once_and_checks - Failed: DID... | 1 passed in 0.53s |
| test-phase hash refusal | `T5-test-phase-before-heldout-open` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check<br>test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened | RED->GREEN | 1 failed, 1 passed, 1 warning in 18.68s / FAILED tests/test_claude_run.py::test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened | 2 passed, 1 warning in 17.01s |
| 7ed8369: claude-scores | `N1-claude-scores-accepts-missing-judgments` in `src/cull/cli.py` | test_claude_scores_from_the_test_judgments | RED->GREEN | 1 failed, 1 warning in 9.73s / FAILED tests/test_claude_run.py::test_claude_scores_from_the_test_judgments | 1 passed, 1 warning in 10.29s |
| 7ed8369: claude-scores | `N2-claude-scores-not-saved` in `src/cull/cli.py` | test_claude_scores_from_the_test_judgments | RED->GREEN | 1 failed, 1 warning in 10.42s / FAILED tests/test_claude_run.py::test_claude_scores_from_the_test_judgments | 1 passed, 1 warning in 9.86s |
| 7ed8369: compare | `N3-claude-pairs-dropped` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | RED->GREEN | 1 failed, 1 warning in 22.36s / FAILED tests/test_compare.py::test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | 1 passed, 1 warning in 22.13s |
| 7ed8369: compare | `N4-h3-cost-share-wrong-band` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | RED->GREEN | 1 failed, 1 warning in 22.51s / FAILED tests/test_compare.py::test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | 1 passed, 1 warning in 22.37s |
| 7ed8369: compare | `N5-h2-reading-inverted` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read<br>test_h2_and_h3_readings_follow_their_pre_registered_rules | RED->GREEN | 1 failed, 1 passed, 1 warning in 37.47s / FAILED tests/test_compare.py::test_h2_and_h3_readings_follow_their_pre_registered_rules | 2 passed, 1 warning in 36.26s |
| 7ed8369: compare | `N6-h3-holds-ignores-verdicts` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read<br>test_h2_and_h3_readings_follow_their_pre_registered_rules | RED->GREEN | 1 failed, 1 passed, 1 warning in 36.41s / FAILED tests/test_compare.py::test_h2_and_h3_readings_follow_their_pre_registered_rules | 2 passed, 1 warning in 36.72s |

27 of 28 mutants RED->GREEN.

## Notes

- `L2-fit-accepts-non-seed-ids` goes red, but through a `ValueError` (the test's one-character fake text gives TF-IDF an empty vocabulary) rather than the `LeakageError` the guard raises: the test cannot pass with the guard removed, but it does not show the guard's own error.
- `T2` is equivalent, not a survivor: see its row.

## Survivors of the first pass, and the tests added for them

The first pass ran each mutant against the tests that existed at 7ed8369. These survived, and the
tests named were added (tests only; `src/` unchanged). The table above is the re-run with them.

- `P3-verdict-ignores-interval`: survived the original tests (no case had a nonzero point with an interval across 0); `test_paired_verdict_comes_from_the_interval_not_the_point` and a verdict assertion in the property test were added.
- `T5-test-phase-before-heldout-open`: survived the original test (its first refusal was also met by the unfrozen-bands check); `test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened` was added.
- `N5-h2-reading-inverted`: survived 7ed8369's test (it checked only that `holds` is a bool, on a lake smaller than k where every contender scores 1.0); `test_h2_and_h3_readings_follow_their_pre_registered_rules` was added.
- `N6-h3-holds-ignores-verdicts`: survived 7ed8369's test (same reason); the same added test covers it.

## 7ed8369's new tests against the code before it (499dcb6)

`git archive 499dcb6 src` with 7ed8369's tests (the two tests that commit added):

```
$ PYTHONPATH=<499dcb6 src> pytest tests/test_claude_run.py::test_claude_scores_from_the_test_judgments tests/test_compare.py::test_claude_and_hybrid_rows_are_compared_and_h2_h3_read
imports ~/scratch/cull-gate/old499f/src/cull/__init__.py
FAILED tests/test_claude_run.py::test_claude_scores_from_the_test_judgments
FAILED tests/test_compare.py::test_claude_and_hybrid_rows_are_compared_and_h2_h3_read
2 failed, 1 warning in 43.77s
$ same two tests on 4429eb7 (unmodified)
2 passed, 1 warning in 42.64s
```
