# Row k: fixes from the third review round, each with its test shown red, then green

Source: a blind whole-tree review of `7ed8369` (nine findings), then a desk review (five lenses) of
the fix diff `cd38fc0..31c66c0`. Every test was committed before its fix (`18e86c0`, `fc29794`,
`498d168`). Everything ran on the box (Debian 12, Python 3.11.2), never on a laptop.

**Red run:** the tests as committed in `18e86c0` (22) against a tree whose `src/`, `scripts/`, `README.md` and
`vertex/` are `cd38fc0`'s (`git archive cd38fc0`, tests replaced): 19 failed, 3 passed. The three that
passed guard behavior that was already correct (the README already ran `claude-scores` before
`compare`; the bands-config recheck; `fetch.sh` with every digest matching).
**Green run:** the same tests on the fixed code (`src/` as at `e8e9e74`): 22 passed. The tamper test (`31c66c0`) and the three desk-review tests (`fc29794`, `498d168`) came later; they are shown red below or by their mutants. Both runs used the CI extras
(`dev dense track claude`). The full suite on the final commit is in `suite.txt`.

| # | Finding | Test (tests/test_fixes_round3.py unless named) | Red on the old code | Fix |
|---|---|---|---|---|
| 1 | README ran `claude-run --phase test` before `hybrid-freeze`, which the test phase requires | `test_readme_freezes_the_bands_before_the_test_phase` | `assert 16 < 14` (freeze listed after the test phase) | `e8e9e74` |
| 2 | `compare` silently dropped contenders with no saved scores (the README already ran `claude-scores` first, since `857102a`) | `test_compare_names_the_contenders_it_skipped_on_stderr`; `test_readme_scores_claude_before_compare` (guard, passed before) | `AssertionError: claude` (no note on stderr) | `923d8c2` |
| 3 | The test phase only logged the qrels and bands digests | `test_test_phase_refuses_when_qrels_changed_after_the_freeze`; `test_test_phase_refuses_a_frozen_record_without_the_qrels_digest`; `test_test_phase_refuses_when_the_bands_file_changed` (guard, passed before) | `KeyError: 'qrels_sha256'` (not recorded); `DID NOT RAISE SystemExit` (a record without the digest ran) | `d42fb39` |
| 4 | `fetch.sh` never compared against the README's digests; NIST DIFFERS and a failed NIST fetch were not errors | `test_expected_digests_match_the_readme`; `test_fetch_fails_on_a_tampered_file`; `test_fetch_fails_when_nist_differs_from_the_mirror`; `test_fetch_fails_when_the_nist_fetch_fails` (fake curl on PATH, no network) | `FileNotFoundError` (no expected file); exit 0 on a tampered file, on DIFFERS and on a failed NIST fetch | `c1bcc7a` |
| 5 | The held-out gate read `selection_key` from rounds not fully judged | `test_heldout_refused_for_a_round_not_fully_judged` | the old code froze the vault and went on to judge; it stopped later, at the held-out check, with a different message | `61092d1` |
| 6 | Held-out labels written in place after each open; a crash between open and write lost them for good | `test_heldout_rerun_recovers_from_a_torn_labels_file`; `test_heldout_rerun_recovers_labels_lost_after_an_open`; `test_heldout_labels_are_written_atomically`; `test_heldout_label_recovery_refuses_a_tampered_vault_file` (added for the recovery's own check; shown red by mutant R3) | `JSONDecodeError` on a torn file; `SystemExit: held-out labels do not cover the held-out ids` after a lost write; no `os.replace` on the labels file | `b6d4c00` |
| 7 | Auth failures ran the whole queue; error records counted toward the 1,000-call usage check | `test_auth_errors_stop_the_queue`; `test_auth_errors_from_the_runner_stop_the_queue`; `test_usage_check_counts_only_successful_judgments` | all 200 (and 50) jobs sent; `assert (130 - 130) == 10` (10 failed calls used up the check, so no further call was made) | `42c03d8` |
| 8 | `vertex/job.yaml` named an L4 spec that never ran | none (config; checked against the recorded run: `crossenc.json` records a Tesla T4 and one job for 206,201,202) | - | `0ef61e4` |
| 9 | Float comparison of estimated rank with k: single and paired bootstraps disagree by one copy at exact ties; recall one ulp above 1 | `test_single_and_paired_paths_agree_at_an_exact_tie_with_k`; `test_exact_ties_with_k_count_inside_on_both_paths` (3,000 random cases against exact `Fraction` arithmetic); `test_recall_is_clamped_to_one`; `test_property_estimator.py::test_copy_counts_and_sorted_copies_agree_at_an_exact_tie_with_k` (was a strict xfail) | `0.333... == 0.0` (counts path dropped the tie copy); a `Fraction` case off by one copy; `1.0000000000000002 <= 1.0` | `33744e3` |
| R1 | Desk review: `cull hybrid` did not check the qrels digest | `test_hybrid_command_refuses_qrels_changed_after_the_freeze`; `test_hybrid_command_accepts_a_record_frozen_before_the_digest` (compatibility guard, passed before) | ran past the frozen-record check with changed qrels | `bf7d952` |
| R2 | Desk review: the bands record's atomic write did not fsync its directory | `test_frozen_bands_record_fsyncs_its_directory` | no fsync on a directory fd | `bf7d952` |
| R3 | Fault injection: `freeze_config`'s own recheck had come to be shadowed by `check_frozen`'s (mutant T4 survived at `31c66c0`) | `test_refreezing_refuses_a_tampered_record` | shown red by mutant T4 at `d46b13d` (`fakes_red.md`) | test only, `498d168` |

## Effect on the recorded results

`compare` was re-run from the saved scores on the box with the fixed estimator (`31c66c0`, scratch
data dir and MLflow store, same inputs). Against the recorded `compare.json`: 1,513 numbers
compared, the largest difference 3.3e-16 (92 paired differences differ in the last bits, from
summation order); every verdict and string is identical. The README's numbers stand.
`coverage-sim` re-run the same way (500 lakes per cell): all 85 numbers identical to the recorded
`coverage_sim.json` (`recheck.txt`).

## Recorded runs and the new refusals

The recorded tuning results (`claude_tune_r0-3.json`) predate the `items_without_judgment` field,
and the recorded bands record predates the qrels digest. On that data directory `claude-run
--phase heldout` now refuses until each tuning round is rerun (it resumes from its judgments, no
new calls), and `claude-run --phase test` refuses (the bands can't be re-frozen once test
judgments exist). Both phases finished before these checks existed; `cull hybrid` still scores
that record.

## Run summaries

Red (tests as committed in `18e86c0`, against `cd38fc0`'s code):
```
PASSED tests/test_fixes_round3.py::test_readme_scores_claude_before_compare
PASSED tests/test_fixes_round3.py::test_test_phase_refuses_when_the_bands_file_changed
PASSED tests/test_fixes_round3.py::test_fetch_passes_when_every_digest_matches
FAILED tests/test_fixes_round3.py::test_readme_freezes_the_bands_before_the_test_phase
FAILED tests/test_fixes_round3.py::test_compare_names_the_contenders_it_skipped_on_stderr
FAILED tests/test_fixes_round3.py::test_test_phase_refuses_when_qrels_changed_after_the_freeze
FAILED tests/test_fixes_round3.py::test_test_phase_refuses_a_frozen_record_without_the_qrels_digest
FAILED tests/test_fixes_round3.py::test_heldout_refused_for_a_round_not_fully_judged
FAILED tests/test_fixes_round3.py::test_heldout_rerun_recovers_from_a_torn_labels_file
FAILED tests/test_fixes_round3.py::test_heldout_rerun_recovers_labels_lost_after_an_open
FAILED tests/test_fixes_round3.py::test_heldout_labels_are_written_atomically
FAILED tests/test_fixes_round3.py::test_usage_check_counts_only_successful_judgments
FAILED tests/test_fixes_round3.py::test_auth_errors_stop_the_queue - assert (...
FAILED tests/test_fixes_round3.py::test_auth_errors_from_the_runner_stop_the_queue
FAILED tests/test_fixes_round3.py::test_expected_digests_match_the_readme - F...
FAILED tests/test_fixes_round3.py::test_fetch_fails_on_a_tampered_file - Asse...
FAILED tests/test_fixes_round3.py::test_fetch_fails_when_nist_differs_from_the_mirror
FAILED tests/test_fixes_round3.py::test_fetch_fails_when_the_nist_fetch_fails
FAILED tests/test_fixes_round3.py::test_single_and_paired_paths_agree_at_an_exact_tie_with_k
FAILED tests/test_fixes_round3.py::test_exact_ties_with_k_count_inside_on_both_paths
FAILED tests/test_fixes_round3.py::test_recall_is_clamped_to_one - assert 1.0...
FAILED tests/test_property_estimator.py::test_copy_counts_and_sorted_copies_agree_at_an_exact_tie_with_k
19 failed, 3 passed, 1 warning in 64.01s (0:01:04)
```

Green (the same tests against the fixed code, `src/` as at `e8e9e74`):
```
PASSED tests/test_fixes_round3.py::test_readme_freezes_the_bands_before_the_test_phase
PASSED tests/test_fixes_round3.py::test_readme_scores_claude_before_compare
PASSED tests/test_fixes_round3.py::test_compare_names_the_contenders_it_skipped_on_stderr
PASSED tests/test_fixes_round3.py::test_test_phase_refuses_when_qrels_changed_after_the_freeze
PASSED tests/test_fixes_round3.py::test_test_phase_refuses_a_frozen_record_without_the_qrels_digest
PASSED tests/test_fixes_round3.py::test_test_phase_refuses_when_the_bands_file_changed
PASSED tests/test_fixes_round3.py::test_heldout_refused_for_a_round_not_fully_judged
PASSED tests/test_fixes_round3.py::test_heldout_rerun_recovers_from_a_torn_labels_file
PASSED tests/test_fixes_round3.py::test_heldout_rerun_recovers_labels_lost_after_an_open
PASSED tests/test_fixes_round3.py::test_heldout_labels_are_written_atomically
PASSED tests/test_fixes_round3.py::test_usage_check_counts_only_successful_judgments
PASSED tests/test_fixes_round3.py::test_auth_errors_stop_the_queue
PASSED tests/test_fixes_round3.py::test_auth_errors_from_the_runner_stop_the_queue
PASSED tests/test_fixes_round3.py::test_expected_digests_match_the_readme
PASSED tests/test_fixes_round3.py::test_fetch_passes_when_every_digest_matches
PASSED tests/test_fixes_round3.py::test_fetch_fails_on_a_tampered_file
PASSED tests/test_fixes_round3.py::test_fetch_fails_when_nist_differs_from_the_mirror
PASSED tests/test_fixes_round3.py::test_fetch_fails_when_the_nist_fetch_fails
PASSED tests/test_fixes_round3.py::test_single_and_paired_paths_agree_at_an_exact_tie_with_k
PASSED tests/test_fixes_round3.py::test_exact_ties_with_k_count_inside_on_both_paths
PASSED tests/test_fixes_round3.py::test_recall_is_clamped_to_one
PASSED tests/test_property_estimator.py::test_copy_counts_and_sorted_copies_agree_at_an_exact_tie_with_k
22 passed, 1 warning in 66.79s (0:01:06)
```

Desk-review items, red (31c66c0 code, tests at fc29794):
```
PASSED tests/test_fixes_round3.py::test_hybrid_command_accepts_a_record_frozen_before_the_digest
FAILED tests/test_fixes_round3.py::test_hybrid_command_refuses_qrels_changed_after_the_freeze
FAILED tests/test_fixes_round3.py::test_frozen_bands_record_fsyncs_its_directory
2 failed, 1 passed, 22 deselected, 1 warning in 22.40s
```

Green for R1-R3: the full suite on `d46b13d` (`suite.txt`, 144 passed).
