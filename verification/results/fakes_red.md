# Row a: faithful fakes, each critical test shown RED with its fault injected

Tested commit `bc8b665` (runtime-identical to the tested commit named in VERIFICATION.md: `src/`, `scripts/`,
`tests/` and the lock file byte-identical). Each fault was injected into a copy of the tree on the box (never
committed); the guarding tests ran against the copy (imported from the copy's `src/`, checked per mutant), then
against the unmodified tree. Runner: `mutants.py` + `mutants_r5.py` (desk scratch, not shipped): the 63 mutants of
round 4 re-run on the changed code (`cli.py` and `claude_judge.py` changed in round 5; U2 re-targeted at the changed
line), plus 12 for the round-5 fixes (H1-H4 config hash in the judgment records, X1-X2 held-out exit codes, S1-S3 a
nonzero CLI exit with text on stdout, L1-L3 the ledger record after the judgments file).

RED->GREEN = at least one guarding test failed on the mutant and all passed on the unmodified tree.

| Guard | Mutant (injected fault) | Guarding tests | Result | On the mutant | Unmodified |
|---|---|---|---|---|---|
| weighted estimator | `E1-unweighted-sample` in `src/cull/estimator.py` | test_sample_keeps_judged_minus_excluded<br>test_recall_hand_computed | RED->GREEN | 2 failed in 1.95s / FAILED tests/test_estimator.py::test_sample_keeps_judged_minus_excluded - ass...; FAILED tests/test_estimator.py::test_recall_hand_computed - assert 0.5 == 0.1. | 2 passed in 0.53s |
| weighted estimator | `E2-rank-by-count-not-weight` in `src/cull/estimator.py` | test_recall_hand_computed<br>test_ties_broken_by_docid | RED->GREEN | 1 failed, 1 passed in 0.60s / FAILED tests/test_estimator.py::test_recall_hand_computed - assert 1.0 == 0.1... | 2 passed in 0.48s |
| weighted estimator | `E3-ties-by-docid-descending` in `src/cull/estimator.py` | test_ties_broken_by_docid | RED->GREEN | 1 failed in 0.60s / FAILED tests/test_estimator.py::test_ties_broken_by_docid - assert 0.0 == 0.1... | 1 passed in 0.47s |
| weighted estimator | `E4-weights-over-all-rows` in `src/cull/estimator.py` | test_weights_are_rows_over_judged<br>test_sample_keeps_judged_minus_excluded | RED->GREEN | 2 failed in 0.56s / FAILED tests/test_estimator.py::test_weights_are_rows_over_judged - assert {1...; FAILED tests/test_estimator.py::test_sample_keeps_judged_minus_excluded - ass. | 2 passed in 0.47s |
| paired bootstrap | `P1-independent-resamples-per-side` in `src/cull/estimator.py` | test_paired_identical_contenders_is_exact_zero_tie<br>test_paired_interval_narrower_than_overlap_rule | RED->GREEN | 1 failed, 1 passed in 1.07s / FAILED tests/test_paired.py::test_paired_interval_narrower_than_overlap_rule | 2 passed in 0.90s |
| paired bootstrap | `P2-copy-count-off-by-one` in `src/cull/estimator.py` | test_counts_recall_equals_expanded_resample<br>test_single_and_paired_paths_agree_at_an_exact_tie_with_k<br>test_exact_ties_with_k_count_inside_on_both_paths<br>test_copy_counts_and_sorted_copies_agree_at_an_exact_tie_with_k | RED->GREEN | 2 failed, 2 passed in 0.84s / FAILED tests/test_fixes_round3.py::test_single_and_paired_paths_agree_at_an_exact_tie_with_k; FAILED tests/test_fixes_round3.py::test_exact_ties_with_k_count_in | 4 passed in 1.54s |
| paired bootstrap | `P3-verdict-ignores-interval` in `src/cull/estimator.py` | test_paired_perfect_beats_inverted<br>test_paired_interval_narrower_than_overlap_rule<br>test_paired_identical_contenders_is_exact_zero_tie<br>test_paired_verdict_comes_from_the_interval_not_the_point<br>test_paired_difference_is_the_difference_on_identical_resamples | RED->GREEN | 2 failed, 3 passed in 6.83s / FAILED tests/test_paired.py::test_paired_verdict_comes_from_the_interval_not_the_point; FAILED tests/test_property_estimator.py::test_paired_difference_is_the_d | 5 passed in 3.66s |
| seed-doc leakage guard | `L1-scored-set-keeps-seed-docs` in `src/cull/estimator.py` | test_seed_docs_never_in_scored_set<br>test_sample_keeps_judged_minus_excluded | RED->GREEN | 2 failed in 12.60s / FAILED tests/test_leakage.py::test_seed_docs_never_in_scored_set - AssertionE...; FAILED tests/test_estimator.py::test_sample_keeps_judged_minus_excluded - Ass. | 2 passed in 2.67s |
| seed-doc leakage guard | `L2-fit-accepts-non-seed-ids` in `src/cull/contenders/linear.py` | test_fit_refuses_non_seed_ids | RED->GREEN | 1 failed in 12.94s / FAILED tests/test_leakage.py::test_fit_refuses_non_seed_ids - ValueError: emp... | 1 passed in 2.07s |
| hybrid band reorder | `H1-band-ignores-likelihood` in `src/cull/hybrid.py` | test_hybrid_scores_restrict_the_full_hybrid_ranking | RED->GREEN | 1 failed in 0.82s / FAILED tests/test_hybrid.py::test_hybrid_scores_restrict_the_full_hybrid_ranking | 1 passed in 0.84s |
| hybrid band reorder | `H2-band-ties-inverted` in `src/cull/hybrid.py` | test_hybrid_scores_restrict_the_full_hybrid_ranking | RED->GREEN | 1 failed in 0.89s / FAILED tests/test_hybrid.py::test_hybrid_scores_restrict_the_full_hybrid_ranking | 1 passed in 0.87s |
| hybrid band reorder | `H3-band-edge-exclusive` in `src/cull/hybrid.py` | test_hybrid_scores_restrict_the_full_hybrid_ranking | RED->GREEN | 1 failed in 0.87s / FAILED tests/test_hybrid.py::test_hybrid_scores_restrict_the_full_hybrid_ranking | 1 passed in 0.85s |
| hybrid band reorder | `H4-seed-docs-in-linear-ranking` in `src/cull/hybrid.py` | test_seed_documents_are_left_out_of_the_linear_ranking | RED->GREEN | 1 failed in 0.58s / FAILED tests/test_hybrid.py::test_seed_documents_are_left_out_of_the_linear_ranking | 1 passed in 0.52s |
| judgment append / torn-line recovery | `J1-no-newline-after-torn-line` in `src/cull/contenders/claude_judge.py` | test_append_after_a_torn_line_keeps_the_new_record | RED->GREEN | 1 failed in 0.71s / FAILED tests/test_claude_judge.py::test_append_after_a_torn_line_keeps_the_new_record | 1 passed in 0.51s |
| judgment append / torn-line recovery | `J2-load-chokes-on-torn-line` in `src/cull/contenders/claude_judge.py` | test_load_judgments_skips_a_torn_last_line<br>test_append_after_a_torn_line_keeps_the_new_record | RED->GREEN | 2 failed in 0.71s / FAILED tests/test_claude_judge.py::test_load_judgments_skips_a_torn_last_line; FAILED tests/test_claude_judge.py::test_append_after_a_torn_line_keeps_the_new_re | 2 passed in 0.50s |
| judgment append / torn-line recovery | `J3-no-fsync` in `src/cull/contenders/claude_judge.py` | test_judgments_are_fsynced_as_they_land | RED->GREEN | 1 failed in 0.67s / FAILED tests/test_claude_judge.py::test_judgments_are_fsynced_as_they_land - ... | 1 passed in 0.48s |
| judgment append / torn-line recovery | `J4-resume-redoes-done-keys` in `src/cull/contenders/claude_judge.py` | test_judge_many_appends_fsyncs_and_resumes | RED->GREEN | 1 failed in 0.76s / FAILED tests/test_claude_judge.py::test_judge_many_appends_fsyncs_and_resumes | 1 passed in 0.55s |
| test-phase hash refusal | `T1-test-phase-skips-frozen-bands-check` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | RED->GREEN | 1 failed, 1 warning in 12.08s / FAILED tests/test_claude_run.py::test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | 1 passed, 1 warning in 11.97s |
| test-phase hash refusal | `T2-test-run-does-not-hash-bands` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | SURVIVED | 1 passed, 1 warning in 12.05s | 1 passed, 1 warning in 12.73s |
| test-phase hash refusal | `T3-test-run-does-not-hash-qrels` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | RED->GREEN | 1 failed, 1 warning in 11.29s / FAILED tests/test_claude_run.py::test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check | 1 passed, 1 warning in 12.34s |
| test-phase hash refusal | `T4-frozen-config-not-rechecked` in `src/cull/hybrid.py` | test_freeze_writes_once_and_checks<br>test_refreezing_refuses_a_tampered_record | RED->GREEN | 1 failed, 1 passed in 0.68s / FAILED tests/test_fixes_round3.py::test_refreezing_refuses_a_tampered_record | 2 passed in 0.51s |
| test-phase hash refusal | `T5-test-phase-before-heldout-open` in `src/cull/cli.py` | test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check<br>test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened | RED->GREEN | 1 failed, 1 passed, 1 warning in 18.13s / FAILED tests/test_claude_run.py::test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened | 2 passed, 1 warning in 17.39s |
| 7ed8369: claude-scores | `N1-claude-scores-accepts-missing-judgments` in `src/cull/cli.py` | test_claude_scores_from_the_test_judgments | RED->GREEN | 1 failed, 1 warning in 9.43s / FAILED tests/test_claude_run.py::test_claude_scores_from_the_test_judgments | 1 passed, 1 warning in 11.66s |
| 7ed8369: claude-scores | `N2-claude-scores-not-saved` in `src/cull/cli.py` | test_claude_scores_from_the_test_judgments | RED->GREEN | 1 failed, 1 warning in 12.17s / FAILED tests/test_claude_run.py::test_claude_scores_from_the_test_judgments | 1 passed, 1 warning in 12.03s |
| 7ed8369: compare | `N3-claude-pairs-dropped` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | RED->GREEN | 1 failed, 1 warning in 25.48s / FAILED tests/test_compare.py::test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | 1 passed, 1 warning in 25.73s |
| 7ed8369: compare | `N4-h3-cost-share-wrong-band` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | RED->GREEN | 1 failed, 1 warning in 25.58s / FAILED tests/test_compare.py::test_claude_and_hybrid_rows_are_compared_and_h2_h3_read | 1 passed, 1 warning in 25.27s |
| 7ed8369: compare | `N5-h2-reading-inverted` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read<br>test_h2_and_h3_readings_follow_their_pre_registered_rules | RED->GREEN | 1 failed, 1 passed, 1 warning in 42.00s / FAILED tests/test_compare.py::test_h2_and_h3_readings_follow_their_pre_registered_rules | 2 passed, 1 warning in 38.98s |
| 7ed8369: compare | `N6-h3-holds-ignores-verdicts` in `src/cull/cli.py` | test_claude_and_hybrid_rows_are_compared_and_h2_h3_read<br>test_h2_and_h3_readings_follow_their_pre_registered_rules | RED->GREEN | 1 failed, 1 passed, 1 warning in 38.94s / FAILED tests/test_compare.py::test_h2_and_h3_readings_follow_their_pre_registered_rules | 2 passed, 1 warning in 36.98s |
| test-phase hash refusal | `T6-check-frozen-config-not-rechecked` in `src/cull/hybrid.py` | test_test_phase_refuses_when_the_bands_file_changed | RED->GREEN | 1 failed, 1 warning in 8.56s / FAILED tests/test_fixes_round3.py::test_test_phase_refuses_when_the_bands_file_changed | 1 passed, 1 warning in 7.75s |
| R3 qrels digest | `Q1-test-phase-ignores-qrels` in `src/cull/cli.py` | test_test_phase_refuses_when_qrels_changed_after_the_freeze<br>test_test_phase_refuses_a_frozen_record_without_the_qrels_digest | RED->GREEN | 2 failed, 1 warning in 14.41s / FAILED tests/test_fixes_round3.py::test_test_phase_refuses_when_qrels_changed_after_the_freeze; FAILED tests/test_fixes_round3.py::test_test_phase_refuses_a_fro | 2 passed, 1 warning in 12.93s |
| R3 qrels digest | `Q2-freeze-does-not-record-qrels` in `src/cull/hybrid.py` | test_test_phase_refuses_when_qrels_changed_after_the_freeze | RED->GREEN | 1 failed, 1 warning in 8.01s / FAILED tests/test_fixes_round3.py::test_test_phase_refuses_when_qrels_changed_after_the_freeze | 1 passed, 1 warning in 7.82s |
| R3 qrels digest | `Q3-record-without-digest-accepted` in `src/cull/hybrid.py` | test_test_phase_refuses_a_frozen_record_without_the_qrels_digest | RED->GREEN | 1 failed, 1 warning in 8.67s / FAILED tests/test_fixes_round3.py::test_test_phase_refuses_a_frozen_record_without_the_qrels_digest | 1 passed, 1 warning in 7.85s |
| R3 qrels digest | `Q4-changed-qrels-accepted` in `src/cull/hybrid.py` | test_test_phase_refuses_when_qrels_changed_after_the_freeze | RED->GREEN | 1 failed, 1 warning in 8.62s / FAILED tests/test_fixes_round3.py::test_test_phase_refuses_when_qrels_changed_after_the_freeze | 1 passed, 1 warning in 7.81s |
| R3 held-out gate | `G1-partly-judged-round-accepted` in `src/cull/cli.py` | test_heldout_refused_for_a_round_not_fully_judged | RED->GREEN | 1 failed, 1 warning in 6.91s / FAILED tests/test_fixes_round3.py::test_heldout_refused_for_a_round_not_fully_judged | 1 passed, 1 warning in 6.39s |
| R3 held-out labels | `A1-labels-written-in-place` in `src/cull/cli.py` | test_heldout_labels_are_written_atomically | RED->GREEN | 1 failed, 1 warning in 8.11s / FAILED tests/test_fixes_round3.py::test_heldout_labels_are_written_atomically | 1 passed, 1 warning in 7.80s |
| R3 held-out labels | `R1-no-recovery-of-lost-labels` in `src/cull/cli.py` | test_heldout_rerun_recovers_from_a_torn_labels_file<br>test_heldout_rerun_recovers_labels_lost_after_an_open | RED->GREEN | 2 failed, 1 warning in 14.18s / FAILED tests/test_fixes_round3.py::test_heldout_rerun_recovers_from_a_torn_labels_file; FAILED tests/test_fixes_round3.py::test_heldout_rerun_recovers_labels_lo | 2 passed, 1 warning in 16.02s |
| R3 held-out labels | `R2-torn-labels-file-raises` in `src/cull/cli.py` | test_heldout_rerun_recovers_from_a_torn_labels_file | RED->GREEN | 1 failed, 1 warning in 8.66s / FAILED tests/test_fixes_round3.py::test_heldout_rerun_recovers_from_a_torn_labels_file | 1 passed, 1 warning in 9.10s |
| R3 held-out labels | `R3-recovery-skips-sealed-hashes` in `src/cull/cli.py` | test_heldout_label_recovery_refuses_a_tampered_vault_file | RED->GREEN | 1 failed, 1 warning in 9.50s / FAILED tests/test_fixes_round3.py::test_heldout_label_recovery_refuses_a_tampered_vault_file | 1 passed, 1 warning in 7.98s |
| R3 judge queue | `U1-auth-errors-do-not-stop` in `src/cull/contenders/claude_judge.py` | test_auth_errors_stop_the_queue<br>test_auth_errors_from_the_runner_stop_the_queue | RED->GREEN | 2 failed in 1.23s / FAILED tests/test_fixes_round3.py::test_auth_errors_stop_the_queue - assert (...; FAILED tests/test_fixes_round3.py::test_auth_errors_from_the_runner_stop_the_q | 2 passed in 0.49s |
| R3 judge queue | `U2-usage-check-counts-errors` in `src/cull/cli.py` | test_usage_check_counts_only_successful_judgments | RED->GREEN | 1 failed, 1 warning in 8.86s / FAILED tests/test_fixes_round3.py::test_usage_check_counts_only_successful_judgments | 1 passed, 1 warning in 8.76s |
| R3 compare | `C1-no-skip-note` in `src/cull/cli.py` | test_compare_names_the_contenders_it_skipped_on_stderr | RED->GREEN | 1 failed, 1 warning in 16.60s / FAILED tests/test_fixes_round3.py::test_compare_names_the_contenders_it_skipped_on_stderr | 1 passed, 1 warning in 16.07s |
| R3 fetch.sh | `F1-digests-not-checked` in `scripts/fetch.sh` | test_fetch_fails_on_a_tampered_file | RED->GREEN | 1 failed in 0.63s / FAILED tests/test_fixes_round3.py::test_fetch_fails_on_a_tampered_file - Asse... | 1 passed in 0.49s |
| R3 fetch.sh | `F2-nist-differs-not-fatal` in `scripts/fetch.sh` | test_fetch_fails_when_nist_differs_from_the_mirror | RED->GREEN | 1 failed in 0.63s / FAILED tests/test_fixes_round3.py::test_fetch_fails_when_nist_differs_from_the_mirror | 1 passed in 0.49s |
| R3 fetch.sh | `F3-nist-fetch-failure-skipped` in `scripts/fetch.sh` | test_fetch_fails_when_the_nist_fetch_fails | RED->GREEN | 1 failed in 0.63s / FAILED tests/test_fixes_round3.py::test_fetch_fails_when_the_nist_fetch_fails | 1 passed in 0.48s |
| R3 estimator | `K1-no-tie-slack` in `src/cull/estimator.py` | test_single_and_paired_paths_agree_at_an_exact_tie_with_k<br>test_exact_ties_with_k_count_inside_on_both_paths<br>test_copy_counts_and_sorted_copies_agree_at_an_exact_tie_with_k | RED->GREEN | 3 failed in 0.64s / FAILED tests/test_fixes_round3.py::test_single_and_paired_paths_agree_at_an_exact_tie_with_k; FAILED tests/test_fixes_round3.py::test_exact_ties_with_k_count_in | 3 passed in 1.30s |
| R3 estimator | `K2-recall-not-clamped` in `src/cull/estimator.py` | test_recall_is_clamped_to_one<br>test_recall_in_unit_interval_and_monotone_in_k | SURVIVED | 2 passed in 1.40s | 2 passed in 1.33s |
| R3 estimator | `K3-single-bootstrap-off-the-shared-path` in `src/cull/estimator.py` | tests/test_estimator.py<br>tests/test_paired.py | RED->GREEN | 1 failed, 20 passed in 3.85s / FAILED tests/test_estimator.py::test_bootstrap_is_seeded_and_brackets_point | 21 passed in 3.54s |
| R3 qrels digest | `Q5-hybrid-command-ignores-qrels` in `src/cull/cli.py` | test_hybrid_command_refuses_qrels_changed_after_the_freeze | RED->GREEN | 1 failed, 1 warning in 8.45s / FAILED tests/test_fixes_round3.py::test_hybrid_command_refuses_qrels_changed_after_the_freeze | 1 passed, 1 warning in 7.90s |
| R3 qrels digest | `Q6-hybrid-command-requires-digest` in `src/cull/cli.py` | test_hybrid_command_accepts_a_record_frozen_before_the_digest | RED->GREEN | 1 failed, 1 warning in 8.67s / FAILED tests/test_fixes_round3.py::test_hybrid_command_accepts_a_record_frozen_before_the_digest | 1 passed, 1 warning in 7.90s |
| R3 qrels digest | `Q7-bands-write-no-dir-fsync` in `src/cull/hybrid.py` | test_frozen_bands_record_fsyncs_its_directory | RED->GREEN | 1 failed in 0.60s / FAILED tests/test_fixes_round3.py::test_frozen_bands_record_fsyncs_its_directory | 1 passed in 0.46s |
| R4 usage-check pause | `W1-pause-ignores-budget` in `src/cull/cli.py` | test_limit_abort_before_the_usage_check_exits_4_not_3<br>test_errors_left_under_the_usage_check_exit_5_not_3 | RED->GREEN | 2 failed, 1 warning in 14.54s / FAILED tests/test_fixes_round4.py::test_limit_abort_before_the_usage_check_exits_4_not_3; FAILED tests/test_fixes_round4.py::test_errors_left_under_the_usage_ch | 2 passed, 1 warning in 14.17s |
| R4 usage-check pause | `W2-abort-at-budget-reads-as-pause` in `src/cull/cli.py` | test_a_limit_stop_that_lands_on_the_budget_is_still_exit_4 | RED->GREEN | 1 failed, 1 warning in 9.43s / FAILED tests/test_fixes_round4.py::test_a_limit_stop_that_lands_on_the_budget_is_still_exit_4 | 1 passed, 1 warning in 9.28s |
| R4 usage-check pause | `W3-no-pause-at-budget` in `src/cull/cli.py` | test_reaching_the_usage_check_still_pauses_with_exit_3<br>test_usage_check_counts_only_successful_judgments | RED->GREEN | 2 failed, 1 warning in 16.09s / FAILED tests/test_fixes_round4.py::test_reaching_the_usage_check_still_pauses_with_exit_3; FAILED tests/test_fixes_round3.py::test_usage_check_counts_only_succe | 2 passed, 1 warning in 15.74s |
| R4 held-out gate | `G2-killed-round-ignored` in `src/cull/cli.py` | test_heldout_refused_while_a_round_was_killed_mid_run | RED->GREEN | 1 failed, 1 warning in 8.97s / FAILED tests/test_fixes_round4.py::test_heldout_refused_while_a_round_was_killed_mid_run | 1 passed, 1 warning in 6.60s |
| R4 held-out gate | `G3-round-config-unchecked` in `src/cull/cli.py` | test_heldout_refused_when_a_round_result_is_for_another_config | RED->GREEN | 1 failed, 1 warning in 9.57s / FAILED tests/test_fixes_round4.py::test_heldout_refused_when_a_round_result_is_for_another_config | 1 passed, 1 warning in 7.55s |
| R4 fetch.sh | `F4-no-redecompress` in `scripts/fetch.sh` | test_fetch_replaces_a_stale_decompressed_qrels | RED->GREEN | 1 failed in 0.83s / FAILED tests/test_fixes_round4.py::test_fetch_replaces_a_stale_decompressed_qrels | 1 passed in 0.69s |
| R4 fetch.sh | `F5-decompress-before-verify` in `scripts/fetch.sh` | test_fetch_never_decompresses_an_unverified_gz | RED->GREEN | 1 failed in 0.80s / FAILED tests/test_fixes_round4.py::test_fetch_never_decompresses_an_unverified_gz | 1 passed in 0.64s |
| R4 judge auth | `U3-auth-status-ignored` in `src/cull/contenders/claude_judge.py` | test_login_failures_are_classified_as_auth | RED->GREEN | 2 failed, 4 passed in 0.78s / FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[-401]; FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_au | 6 passed in 0.62s |
| R4 judge auth | `U4-auth-phrases-ignored` in `src/cull/contenders/claude_judge.py` | test_login_failures_are_classified_as_auth<br>test_login_failure_on_stderr_is_classified_as_auth<br>test_a_lapsed_login_stops_the_queue | RED->GREEN | 5 failed, 3 passed in 1.36s / FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[Invalid API key \xb7 Please run /login-None]; FAILED tests/test_fixes_round4.py::t | 8 passed in 0.64s |
| R4 desk review | `M1-results-written-in-place` in `src/cull/cli.py` | test_results_files_are_written_atomically | RED->GREEN | 1 failed, 1 warning in 7.48s / FAILED tests/test_fixes_round4.py::test_results_files_are_written_atomically | 1 passed, 1 warning in 6.92s |
| R4 desk review | `M2-torn-results-raises` in `src/cull/cli.py` | test_heldout_refuses_a_torn_tuning_results_file | RED->GREEN | 1 failed, 1 warning in 7.32s / FAILED tests/test_fixes_round4.py::test_heldout_refuses_a_torn_tuning_results_file | 1 passed, 1 warning in 6.92s |
| R4 desk review | `U5-any-401-403-is-auth` in `src/cull/contenders/claude_judge.py` | test_a_bare_401_or_403_in_other_text_is_not_auth | RED->GREEN | 3 failed in 0.78s / FAILED tests/test_fixes_round4.py::test_a_bare_401_or_403_in_other_text_is_not_auth[TypeError at cli.js:403:12]; FAILED tests/test_fixes_round4.py::test_a_bare_ | 3 passed in 0.59s |
| R4 desk review | `F6-no-sums-on-mismatch` in `scripts/fetch.sh` | test_fetch_writes_the_digests_even_when_they_do_not_match | RED->GREEN | 1 failed in 0.78s / FAILED tests/test_fixes_round4.py::test_fetch_writes_the_digests_even_when_they_do_not_match | 1 passed in 0.61s |
| R5 config hash | `H1-hash-not-written` in `src/cull/contenders/claude_judge.py` | test_judgment_records_carry_the_config_hash<br>test_tune_rerun_with_the_same_config_still_resumes | RED->GREEN | 2 failed, 1 warning in 12.58s / FAILED tests/test_fixes_round5.py::test_judgment_records_carry_the_config_hash; FAILED tests/test_fixes_round5.py::test_tune_rerun_with_the_same_config_still_re | 2 passed, 1 warning in 12.53s |
| R5 config hash | `H2-load-ignores-hash` in `src/cull/contenders/claude_judge.py` | test_tune_rerun_after_a_config_edit_judges_again<br>test_load_judgments_filters_by_config_hash | RED->GREEN | 2 failed, 1 warning in 8.47s / FAILED tests/test_fixes_round5.py::test_tune_rerun_after_a_config_edit_judges_again; FAILED tests/test_fixes_round5.py::test_load_judgments_filters_by_config_ha | 2 passed, 1 warning in 8.36s |
| R5 config hash | `H3-unhashed-tune-records-accepted` in `src/cull/cli.py` | test_tune_records_without_a_hash_are_judged_again | RED->GREEN | 1 failed, 1 warning in 8.39s / FAILED tests/test_fixes_round5.py::test_tune_records_without_a_hash_are_judged_again | 1 passed, 1 warning in 8.29s |
| R5 config hash | `H4-unhashed-heldout-test-records-rejected` in `src/cull/cli.py` | test_heldout_and_test_judgments_without_a_hash_still_load | RED->GREEN | 1 failed, 1 warning in 10.90s / FAILED tests/test_fixes_round5.py::test_heldout_and_test_judgments_without_a_hash_still_load | 1 passed, 1 warning in 11.02s |
| R5 held-out exit codes | `X1-heldout-limit-stop-not-4` in `src/cull/cli.py` | test_heldout_stopped_by_a_limit_exits_4 | RED->GREEN | 1 failed, 1 warning in 7.20s / FAILED tests/test_fixes_round5.py::test_heldout_stopped_by_a_limit_exits_4 - ... | 1 passed, 1 warning in 6.84s |
| R5 held-out exit codes | `X2-heldout-items-left-not-5` in `src/cull/cli.py` | test_heldout_with_items_left_without_judgment_exits_5 | RED->GREEN | 1 failed, 1 warning in 7.48s / FAILED tests/test_fixes_round5.py::test_heldout_with_items_left_without_judgment_exits_5 | 1 passed, 1 warning in 6.84s |
| R5 nonzero exit | `S1-stdout-not-classified` in `src/cull/contenders/claude_judge.py` | test_login_failure_on_stdout_is_classified_as_auth | RED->GREEN | 1 failed in 0.72s / FAILED tests/test_fixes_round5.py::test_login_failure_on_stdout_is_classified_as_auth | 1 passed in 0.53s |
| R5 nonzero exit | `S2-text-stdout-returned` in `src/cull/contenders/claude_judge.py` | test_login_failure_on_stdout_is_classified_as_auth<br>test_other_text_on_stdout_with_a_nonzero_exit_is_a_runner_error | RED->GREEN | 2 failed in 0.76s / FAILED tests/test_fixes_round5.py::test_login_failure_on_stdout_is_classified_as_auth; FAILED tests/test_fixes_round5.py::test_other_text_on_stdout_with_a_nonze | 2 passed in 0.55s |
| R5 nonzero exit | `S3-json-reply-on-nonzero-dropped` in `src/cull/contenders/claude_judge.py` | test_a_json_reply_with_a_nonzero_exit_is_still_parsed | RED->GREEN | 1 failed in 0.70s / FAILED tests/test_fixes_round5.py::test_a_json_reply_with_a_nonzero_exit_is_still_parsed | 1 passed in 0.53s |
| R5 ledger order | `L1-no-judgments-file-before-record` in `src/cull/cli.py` | test_a_tune_round_killed_after_the_ledger_record_blocks_the_heldout_check | RED->GREEN | 1 failed, 1 warning in 8.68s / FAILED tests/test_fixes_round5.py::test_a_tune_round_killed_after_the_ledger_record_blocks_the_heldout_check | 1 passed, 1 warning in 6.78s |
| R5 ledger order | `L2-record-before-texts` in `src/cull/cli.py` | test_a_tune_round_killed_loading_texts_is_not_in_the_ledger_unseen | RED->GREEN | 1 failed, 1 warning in 7.20s / FAILED tests/test_fixes_round5.py::test_a_tune_round_killed_loading_texts_is_not_in_the_ledger_unseen | 1 passed, 1 warning in 6.71s |
| R5 ledger order | `L3-round-not-recorded` in `src/cull/cli.py` | test_a_completed_tune_round_is_still_in_the_ledger | RED->GREEN | 1 failed, 1 warning in 7.10s / FAILED tests/test_fixes_round5.py::test_a_completed_tune_round_is_still_in_the_ledger | 1 passed, 1 warning in 6.70s |

73 of 75 mutants RED->GREEN; 2 equivalent (T2, K2, as in rounds 3 and 4; reported SURVIVED by the runner), 0 other survivors.

## Notes

- `T2` is equivalent (as in the previous round): `scoring_run` also tags `sha256.hybrid_bands` because the test phase passes the bands file as an input; removing that input is `T3`, which goes red.
- `K2` (the clamp of recall to [0, 1] removed) is equivalent on this code. The old point path summed the relevant weights inside the budget and all relevant weights as two different arrays, and could land one ulp above 1 (`test_recall_is_clamped_to_one` went red on `cd38fc0`). The shared copy-count arithmetic sums the same elements in the same order when every relevant copy is inside, so the ratio is exactly 1; the clamp stays as a backstop.
- `T4` survived the first run of this round (on `31c66c0`): `check_frozen` had gained its own recheck, which shadowed `freeze_config`'s in the old guarding test. `test_refreezing_refuses_a_tampered_record` (`498d168`) was added; the table is the run on `d46b13d`.
- `L2-fit-accepts-non-seed-ids` goes red through a `ValueError` (the test's one-character fake text gives TF-IDF an empty vocabulary) rather than the `LeakageError` the guard raises, as before.

## Previous rounds

Round 4 (on `f716026`): 61 of 63 RED->GREEN, T2 and K2 equivalent, no survivors.
Round 3 (on `d46b13d`): 48 of 50 RED->GREEN, T2 and K2 equivalent, no survivors.

### Survivors of the first pass (round 2), and the tests added for them

The first pass ran each mutant against the tests that existed at 7ed8369. These survived, and the
tests named were added (tests only; `src/` unchanged). The table above is the re-run with them.

- `P3-verdict-ignores-interval`: survived the original tests (no case had a nonzero point with an interval across 0); `test_paired_verdict_comes_from_the_interval_not_the_point` and a verdict assertion in the property test were added.
- `T5-test-phase-before-heldout-open`: survived the original test (its first refusal was also met by the unfrozen-bands check); `test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened` was added.
- `N5-h2-reading-inverted`: survived 7ed8369's test (it checked only that `holds` is a bool, on a lake smaller than k where every contender scores 1.0); `test_h2_and_h3_readings_follow_their_pre_registered_rules` was added.
- `N6-h3-holds-ignores-verdicts`: survived 7ed8369's test (same reason); the same added test covers it.

### 7ed8369's new tests against the code before it (499dcb6)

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


## Round 6 (security scan of 6367b74): faults injected into the changed code

Tested commit `b432532` (runtime-identical to `5c62af9`: `src/`, `scripts/`, the lock file and
`pyproject.toml` byte-identical). Same method as above: each fault injected into a copy of the tree on
specter-lid (never committed), its `src/` first on `sys.path` (checked per mutant), the guarding tests run
against the copy, then against the unmodified tree. Runner: `mutants_r6.py` (desk scratch, not shipped).

| Mutant (injected fault) | Guarding tests | Result | On the mutant | Unmodified |
|---|---|---|---|---|
| `D1-digests-not-compared` in `src/cull/nist.py` | test_a_tampered_toolkit_file_is_refused | RED->GREEN | 2 failed | 2 passed |
| `D2-missing-expected-file-allowed` in `src/cull/nist.py` | test_the_toolkit_is_refused_without_the_pinned_digests | RED->GREEN | 1 failed | 1 passed |
| `D3-expected-file-wrong-place` in `src/cull/nist.py` | test_the_pinned_digests_are_found_in_the_repo | RED->GREEN | 1 failed | 1 passed |
| `R1-no-tmp-rewrite` in `src/cull/nist.py` | test_planted_tmp_files_are_never_used<br>test_scratch_dir_is_private_and_inside_the_workdir | RED->GREEN | 2 failed | 2 passed |
| `R2-scratch-outside-workdir` in `src/cull/nist.py` | test_scratch_dir_is_private_and_inside_the_workdir | RED->GREEN | 1 failed | 1 passed |
| `R3-scratch-world-writable` in `src/cull/nist.py` | test_scratch_dir_is_private_and_inside_the_workdir | RED->GREEN | 1 failed | 1 passed |
| `R4-no-leftover-tmp-check` in `src/cull/nist.py` | test_a_script_still_naming_tmp_after_the_rewrite_is_refused | RED->GREEN | 1 failed | 1 passed |
| `R5-original-copied-not-rewrite` in `src/cull/nist.py` | test_planted_tmp_files_are_never_used | RED->GREEN | 1 failed | 1 passed |
| `V1-full-environment` in `src/cull/nist.py` | test_the_toolkit_gets_a_minimal_environment | RED->GREEN | 1 failed | 1 passed |
| `V2-no-lc-all` in `src/cull/nist.py` | test_the_toolkit_gets_a_minimal_environment | RED->GREEN | 1 failed | 1 passed |
| `F1-failing-file-left-in-raw` in `scripts/fetch.sh` | test_fetch_moves_a_file_that_fails_its_digest_out_of_raw | RED->GREEN | 2 failed | 2 passed |
| `F2-every-file-moved` in `scripts/fetch.sh` | test_fetch_moves_a_file_that_fails_its_digest_out_of_raw | RED->GREEN | 2 failed | 2 passed |
| `F3-failing-digest-not-written` in `scripts/fetch.sh` | test_fetch_moves_a_file_that_fails_its_digest_out_of_raw | RED->GREEN | 2 failed | 2 passed |
| `B1-bm25-checks-late` in `src/cull/cli.py` | test_bm25_refuses_a_tampered_toolkit_before_any_work | RED->GREEN | 1 failed | 1 passed |
| `F4-decompressed-qrels-kept` in `scripts/fetch.sh` | test_fetch_removes_the_decompressed_qrels_when_a_digest_fails | RED->GREEN | 1 failed | 1 passed |

15 of 15 mutants RED->GREEN, no survivors (run on `b432532`, and again on `4d465c8`, which adds only the
README's counts: 15 of 15 again).

Round 4's six `fetch.sh` mutants (F1-F6 above, same injected faults and guarding tests) were re-run on
`4d465c8` (runner `mutants_fetch_old.py`, desk scratch): 5 RED->GREEN; **F5-decompress-before-verify
SURVIVED, now equivalent**: it decompresses the bad `.gz` before the digest check, and round 6's failure
branch (R2) then removes the decompressed file before exit 1, so the end state equals the unmodified
tree's (the bad content exists in `raw/` only while the script runs). Its guard,
`test_fetch_never_decompresses_an_unverified_gz`, now checks that end state. The other 69 mutants
above target `estimator.py`, `hybrid.py`, `linear.py`, `claude_judge.py` and `cli.py` lines round 6 did
not change, and were not re-run.

## Round 7 (blind review of 4d465c8): faults injected into the changed code

Tested commit `c25424f`, same method; runner `mutants_r7.py` (desk scratch, not shipped).
All in `src/cull/contenders/claude_judge.py` (`_kind`, `parse_reply`) unless named.

| Mutant (injected fault) | Guarding tests | Result |
|---|---|---|
| `K1-limit-code-anywhere` (429/529 anywhere) | crash tests | RED->GREEN |
| `K2-auth-fragment` ("auth" anywhere) | crash tests | RED->GREEN |
| `K3-status-code-ignored` | test_real_limit_and_login_messages_still_stop | RED->GREEN |
| `K4-auth-words-dropped` | test_real_limit_and_login_messages_still_stop | RED->GREEN |
| `K5-strict-status-context` (only "api error"/"status") | test_text_only_limit_wordings_still_stop | RED->GREEN |
| `K6-string-status-ignored` | test_a_limit_status_given_as_a_string_still_stops | RED->GREEN |
| `K7-string-status-not-passed` (parse_reply) | test_a_limit_status_given_as_a_string_still_stops | RED->GREEN |
| `K8-no-reason-phrase` ("too many requests") | test_text_only_limit_wordings_still_stop | RED->GREEN |
| `K10-no-authorization-phrases` | test_authorization_wordings_are_auth | **SURVIVED, equivalent**: R3's standalone-word rule (`_AUTH_ALONE`) also matches "Authorization failed" and "Failed to authenticate"; `K18` removes that rule and goes red |
| `K11-bare-rate-limit` | crash tests; test_the_words_inside_paths_and_identifiers_are_not_stops | RED->GREEN |
| `K12-authorization-word` | crash tests | RED->GREEN |
| `K13-no-ascii-check` | test_a_malformed_string_status_does_not_crash | RED->GREEN |
| `K14-no-http-version` | test_text_only_limit_wordings_still_stop | RED->GREEN |
| `K15-no-quote` | test_text_only_limit_wordings_still_stop | RED->GREEN |
| `K16-no-camel-statuscode` | test_text_only_limit_wordings_still_stop | RED->GREEN |
| `K17-rate-limit-in-paths` | test_the_words_inside_paths_and_identifiers_are_not_stops | RED->GREEN |
| `K18-auth-alone-dropped` | test_standalone_rate_limit_and_authorization_words_still_stop | RED->GREEN |
| `K19-rate-limit-alone-dropped` | test_standalone_rate_limit_and_authorization_words_still_stop | RED->GREEN |
| `K20-auth-in-identifiers` | test_the_words_inside_paths_and_identifiers_are_not_stops; crash tests | RED->GREEN |
| `S1-shim-ignores-file-args` in `src/cull/nist.py` | test_the_dos2unix_fallback_converts_files_in_place_and_stdin | RED->GREEN |
| `S2-shim-file-not-replaced` in `src/cull/nist.py` | same | RED->GREEN |
| `S3-shim-stdin-dropped` in `src/cull/nist.py` | same | RED->GREEN |

21 of 22 RED->GREEN, 1 equivalent (K10). (Round 7's S1-S3 are not round 5's S1-S3.) **Not re-run on
`c25424f`:** round 4's `U3`, `U4`, `U5` and round 5's `S1`-`S3`, which target `_kind` or its callers
(their guarding tests pass in the round-7 suite, `suite.txt`), and round 6's mutants (round 7 does not
touch the lines they target).
