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

# Round 4: fixes from the fourth review round, each with its test shown red, then green

Source: a blind whole-tree review of `d46b13d` (six findings), then a desk review (four lenses:
bug scan, history, earlier rounds' findings, comments and docs) of the fix diff `c7aa417..4724fb4`,
and a second blind read of the follow-up diff `4724fb4..f716026`. Every test was committed before
its fix (`d7c3173`, `4724fb4`, `6d1f148`). Everything ran on the box (specter-lid, Debian 12,
Python 3.11.2, uv 0.13.7), never on a laptop, with all four extras (`dev dense track claude`).

**Red runs:**
- The tests as committed in `d7c3173` against `c7aa417`'s code (the tree at `d7c3173` changes only
  `tests/`): 13 failed, 32 passed. The six round-4 tests that passed are guards for behavior that
  was already right (the pause still happens at the budget; a complete round still opens the set;
  a missing qrels file is decompressed; a bad `.gz` is never decompressed; "API Error: 401
  Unauthorized" already held "auth"; a rate limit stays a rate limit). The 26 round-3 tests also
  passed, with the fixture moved to `conftest.py` and the fetch fake serving a real gzip.
- `4724fb4`'s added test against `c7aa417`'s code: 1 failed.
- `6d1f148`'s desk-review tests against `4724fb4`'s code: 6 failed.

**Green:** `tests/test_fixes_round4.py` on `f716026`: 26 passed. The full suite on the final commit
is in `suite.txt`.

| # | Finding | Test (tests/test_fixes_round4.py) | Red on the old code | Fix |
|---|---|---|---|---|
| 1 | Test phase: `paused_at_usage_check` set whenever items remained, checked before the limit abort; a run stopped by 8 limit errors after a few calls exited 3 ("usage check"), inviting `--past-usage-check` | `test_limit_abort_before_the_usage_check_exits_4_not_3`; `test_errors_left_under_the_usage_check_exit_5_not_3`; `test_a_limit_stop_that_lands_on_the_budget_is_still_exit_4`; `test_reaching_the_usage_check_still_pauses_with_exit_3` (guard) | `assert 3 == 4`; `assert 3 == 5`; `assert 3 == 4` (at the budget) | `90aa11b` |
| 2 | Held-out gate considered only rounds with a results file; a round killed mid-run, or a result for another config, was skipped and the sealed set could be spent on a pick that left it out | `test_heldout_refused_while_a_round_was_killed_mid_run`; `test_heldout_refused_when_a_round_result_is_for_another_config`; `test_heldout_runs_when_every_started_round_is_complete` (guard) | `DID NOT RAISE SystemExit` (both) | `90aa11b` |
| 3 | `fetch.sh` decompressed the qrels only when missing; a stale or edited `qrels.t10legallearn` survived a rerun | `test_fetch_replaces_a_stale_decompressed_qrels`; `test_fetch_decompresses_when_the_qrels_file_is_missing` and `test_fetch_never_decompresses_an_unverified_gz` (guards) | `b'stale or edited\n' == b'fake qrels.t10legallearn\n'` | `a8a4b28` |
| 4 | Auth errors classified by the substring "auth" only: status 401/403 and "Invalid API key · Please run /login" or "Not logged in" were `other`, so a lapsed login ran the whole queue | `test_login_failures_are_classified_as_auth` (6 cases); `test_login_failure_on_stderr_is_classified_as_auth` (fake CLI on `CULL_CLAUDE_BIN`); `test_a_lapsed_login_stops_the_queue`; `test_a_rate_limit_is_still_a_rate_limit` (guard) | `'cli_error:other' == 'cli_error:auth'` (5 of 6 cases); `'exit_1:other'`; queue not aborted | `74495eb` |
| 5 | README's install line runs 71 of the tests; no command for the full suite | `test_readme_gives_the_full_suite_command` | the command is not in the README | `350b47d`; counts `d4cb9ac` |
| 6 | VERIFICATION rows g/l said the walkthrough was not re-run on `d46b13d` | none (docs) | - | VERIFICATION.md, the evidence commit after `d4cb9ac` |
| D1 | Desk review: a torn `claude_tune_r{n}.json` (results written in place) crashed the held-out gate with a traceback | `test_heldout_refuses_a_torn_tuning_results_file`; `test_results_files_are_written_atomically` | `JSONDecodeError`; no `os.replace` on the results file | `9db9fd9` |
| D2 | Desk review: the new `\b40[13]\b` match made any 401/403 in error text auth (e.g. `cli.js:403:12`), stopping the queue on a crash | `test_a_bare_401_or_403_in_other_text_is_not_auth` (3 cases) | `'auth' == 'other'` | `80be2e6` |
| D3 | Desk review: on a digest mismatch `fetch.sh` (after fix 3) left an earlier run's `SHA256SUMS` in place | `test_fetch_writes_the_digests_even_when_they_do_not_match` | `... seed.csv' in 'stale\n'` | `0aa8ca2` |

Desk-review items not changed, with the reason:
- A run whose ~1,000 calls include non-stop errors pauses with exit 3: by design. The check is on
  calls spent (usage), which errors also spend; round 3's fix kept error records from counting
  across invocations, and that still holds.
- The narrowed auth pattern misses wordings like "status code 401" or "HTTP 401" that carry no
  other auth word and no structured status (reviewer confidence 25). The CLI reports the status in
  `api_error_status`, which is classified first.
- Limit words are checked before auth words, so a message naming both counts as the limit: as
  DESIGN states; either one stops the queue.

## Round 4 run summaries

Red (tests as committed in `d7c3173`, against `c7aa417`'s code):
```
FAILED tests/test_fixes_round4.py::test_limit_abort_before_the_usage_check_exits_4_not_3
FAILED tests/test_fixes_round4.py::test_errors_left_under_the_usage_check_exit_5_not_3
FAILED tests/test_fixes_round4.py::test_heldout_refused_while_a_round_was_killed_mid_run
FAILED tests/test_fixes_round4.py::test_heldout_refused_when_a_round_result_is_for_another_config
FAILED tests/test_fixes_round4.py::test_fetch_replaces_a_stale_decompressed_qrels
FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[Invalid API key \xb7 Please run /login-None]
FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[-401]
FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[Request failed-403]
FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[API Error: 403 Forbidden-None]
FAILED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[Not logged in \xb7 Please run /login-None]
FAILED tests/test_fixes_round4.py::test_login_failure_on_stderr_is_classified_as_auth
FAILED tests/test_fixes_round4.py::test_a_lapsed_login_stops_the_queue
FAILED tests/test_fixes_round4.py::test_readme_gives_the_full_suite_command
PASSED tests/test_fixes_round4.py::test_reaching_the_usage_check_still_pauses_with_exit_3
PASSED tests/test_fixes_round4.py::test_heldout_runs_when_every_started_round_is_complete
PASSED tests/test_fixes_round4.py::test_fetch_decompresses_when_the_qrels_file_is_missing
PASSED tests/test_fixes_round4.py::test_fetch_never_decompresses_an_unverified_gz
PASSED tests/test_fixes_round4.py::test_login_failures_are_classified_as_auth[API Error: 401 Unauthorized-None]
PASSED tests/test_fixes_round4.py::test_a_rate_limit_is_still_a_rate_limit
(+ the 26 tests of test_fixes_round3.py: passed)
13 failed, 32 passed, 1 warning in 149.81s (0:02:29)
```

Red (`4724fb4`'s added test, against `c7aa417`'s code):
```
FAILED tests/test_fixes_round4.py::test_a_limit_stop_that_lands_on_the_budget_is_still_exit_4
1 failed, 1 warning in 30.84s
```

Red (`6d1f148`'s desk-review tests, against `4724fb4`'s code):
```
FAILED tests/test_fixes_round4.py::test_heldout_refuses_a_torn_tuning_results_file
FAILED tests/test_fixes_round4.py::test_results_files_are_written_atomically
FAILED tests/test_fixes_round4.py::test_a_bare_401_or_403_in_other_text_is_not_auth[TypeError at cli.js:403:12]
FAILED tests/test_fixes_round4.py::test_a_bare_401_or_403_in_other_text_is_not_auth[read 401 bytes]
FAILED tests/test_fixes_round4.py::test_a_bare_401_or_403_in_other_text_is_not_auth[line 403]
FAILED tests/test_fixes_round4.py::test_fetch_writes_the_digests_even_when_they_do_not_match
6 failed, 20 deselected, 1 warning in 36.73s
```

Green (`tests/test_fixes_round4.py` on `f716026`):
```
26 passed, 1 warning in 89.92s (0:01:29)
```

# Round 5: fixes from the fifth review round, each with its test shown red, then green

Source: a blind whole-tree review of `d4cb9ac` (four findings, all in the Claude judging runner),
then a desk review (bug scan; history and earlier rounds' findings; code comments and DESIGN) of
the fix diff `62937f0..bc8b665`. Every test was committed before its fix (`c726a36`). Everything ran
on the box (specter-lid, Debian 12, Python 3.11.2, uv 0.13.7), never on a laptop, with all four
extras (`dev dense track claude`). The shipped tree on the box was checked against git each time
(sha256 over every file, the same digest on both ends).

**Red run:** the tests as committed in `c726a36` against `d4cb9ac`'s code (`git archive d4cb9ac`,
`tests/` replaced from `c726a36`): 10 failed, 4 passed. The four that passed are guards for
behavior that was already right (an unchanged config still resumes with no calls; held-out and
test records without a hash still load and `claude-scores` still scores them; the CLI's JSON reply
on a nonzero exit still reaches `parse_reply`; a completed tuning round is still in the ledger).
**Green:** `tests/test_fixes_round5.py` on `bc8b665`: 14 passed. The full suite is in `suite.txt`.

| # | Finding | Test (tests/test_fixes_round5.py) | Red on the old code | Fix |
|---|---|---|---|---|
| 1 | Judgment records did not carry the config hash: after an edit to a round's rubric, model or effort, `--phase tune --round N` made 0 calls and restamped `claude_tune_rN.json` with the new hash, so the held-out gate accepted a round judged under the old config | `test_tune_rerun_after_a_config_edit_judges_again`; `test_judgment_records_carry_the_config_hash`; `test_tune_records_without_a_hash_are_judged_again`; `test_load_judgments_filters_by_config_hash`; `test_tune_rerun_with_the_same_config_still_resumes` and `test_heldout_and_test_judgments_without_a_hash_still_load` (guards) | `assert (72 - 72) == 72` (no call after the edit, and none for unhashed records); no `config_hash` in the records; `TypeError` (no filter) | `962c4b6` |
| 2 | `--phase heldout` stopped by a limit or failed login exited 1 (the "no judgment" message as the exit code), not 4; items left exited 1, not 5 | `test_heldout_stopped_by_a_limit_exits_4`; `test_heldout_with_items_left_without_judgment_exits_5` | `'48 held-out items have no judgment; ...' == 4`; `'16 held-out items ...' == 5` | `fba3900` |
| 3 | A nonzero CLI exit with plain text on stdout was handed to `parse_reply` (`cli_output_not_json`), so a login failure printed on stdout never counted as auth | `test_login_failure_on_stdout_is_classified_as_auth`; `test_other_text_on_stdout_with_a_nonzero_exit_is_a_runner_error`; `test_a_json_reply_with_a_nonzero_exit_is_still_parsed` (guard) | `DID NOT RAISE RunnerError` (both) | `7956aac` |
| 4 | `record_tune` wrote the round to the judge-kit ledger before the texts loaded and before the judgments file existed; a round that died there was in the ledger but invisible to the held-out gate (smaller of the two fixes offered: the judgments file is now created first, then the ledger record) | `test_a_tune_round_killed_after_the_ledger_record_blocks_the_heldout_check`; `test_a_tune_round_killed_loading_texts_is_not_in_the_ledger_unseen`; `test_a_completed_tune_round_is_still_in_the_ledger` (guard) | `DID NOT RAISE SystemExit` (the held-out set opened over round 0 alone); the ledger listed round 1 with no judgments file | `74ecac1` |

Docs: DESIGN states the hash rule, the ledger order, the held-out exits 4 and 5 and the stdout+stderr
classification (`bc8b665`); the README's suite counts (the evidence commit after `bc8b665`).

**Effect on the recorded runs.** The recorded judgments files carry no hash. Held-out and test
records without one still count (the vault ties those phases to one frozen config), so
`claude-scores`, `hybrid` and `compare` read the recorded test judgments as before. A tuning round
rerun on that data now judges every item again (new calls) instead of resuming: its records can't
show which config judged them. The held-out phase on the recorded data had already finished.

Desk-review items not changed, with the reason (no item scored 80 or more):
- Classifying stdout and stderr together on a nonzero exit widens the input of `_kind`'s loose
  substrings ("auth", "429", "timeout"), so a crash that prints such text on stdout could stop the
  queue as a limit or login (reviewer confidence 35). The stop is visible (exit 4) and costs no
  wrong result; before this fix the same text on stderr was already classified that way, and the
  finding asked for exactly this classification.
- The held-out phase writes no results file when it exits 4 or 5 (confidence 20): unchanged
  behavior; nothing is opened, and the held-out gate reads only the tuning results files.
- `claude-scores` and `hybrid` load the test judgments without the hash filter (confidence 25): the
  test phase runs only for the config the vault was opened for, so the file holds one config.

## Round 5 run summaries

Red (tests as committed in `c726a36`, against `d4cb9ac`'s code):
```
PASSED tests/test_fixes_round5.py::test_tune_rerun_with_the_same_config_still_resumes
PASSED tests/test_fixes_round5.py::test_heldout_and_test_judgments_without_a_hash_still_load
PASSED tests/test_fixes_round5.py::test_a_json_reply_with_a_nonzero_exit_is_still_parsed
PASSED tests/test_fixes_round5.py::test_a_completed_tune_round_is_still_in_the_ledger
FAILED tests/test_fixes_round5.py::test_tune_rerun_after_a_config_edit_judges_again
FAILED tests/test_fixes_round5.py::test_judgment_records_carry_the_config_hash
FAILED tests/test_fixes_round5.py::test_tune_records_without_a_hash_are_judged_again
FAILED tests/test_fixes_round5.py::test_load_judgments_filters_by_config_hash
FAILED tests/test_fixes_round5.py::test_heldout_stopped_by_a_limit_exits_4 - ...
FAILED tests/test_fixes_round5.py::test_heldout_with_items_left_without_judgment_exits_5
FAILED tests/test_fixes_round5.py::test_login_failure_on_stdout_is_classified_as_auth
FAILED tests/test_fixes_round5.py::test_other_text_on_stdout_with_a_nonzero_exit_is_a_runner_error
FAILED tests/test_fixes_round5.py::test_a_tune_round_killed_after_the_ledger_record_blocks_the_heldout_check
FAILED tests/test_fixes_round5.py::test_a_tune_round_killed_loading_texts_is_not_in_the_ledger_unseen
10 failed, 4 passed, 1 warning in 77.89s (0:01:17)
```

Green (`tests/test_fixes_round5.py` on `bc8b665`):
```
14 passed, 1 warning in 83.79s (0:01:23)
```

# Round 6: the security scan's finding, each test shown red, then green

Source: a claude-security whole-repo scan of `6367b74` (one MEDIUM finding, 2 of 2 verifiers), then a
desk review (bug scan, history and earlier rounds, comments and docs; no CLAUDE.md in this repo) of
the fix diff `6367b74..db1f87e`, and a blind read of the review-fix diff `db1f87e..b432532`. Every
test was committed before its fix (`60f4695`, `db1f87e`, `bafeb3e`). Everything ran on specter-lid
(Debian 12, Python 3.11.2), job `job-cull-fix6-b432532`, CI extras (`dev dense track claude`).

**Red run:** `tests/test_fixes_round6.py` as at `5c62af9` against `f7b00ef`'s code (`git archive f7b00ef`,
`tests/` replaced): 13 failed, 0 passed. The two desk-review tests also against `db1f87e`'s code (the
code before their fixes): 2 failed. **Green:** the same file on `b432532`: 13 passed. The full suite on
`4d465c8` (runtime-identical to `b432532`; adds the README's counts) is in `suite.txt`.

| # | Finding | Test (tests/test_fixes_round6.py) | Red on the old code | Fix |
|---|---|---|---|---|
| 1 | `run_toolkit` ran NIST's `dolegal10eval` as published: it compiles to and reads fixed `/tmp` paths (`/tmp/calc1`, `/tmp/calc2`, `/tmp/pre`, `/tmp/joined`, `/tmp/summary`), so on a shared host another local user could pre-plant them and run code as the operator or alter the cross-check | `test_planted_tmp_files_are_never_used` (a planted, non-writable `/tmp` binary and data file); `test_scratch_dir_is_private_and_inside_the_workdir`; `test_a_script_still_naming_tmp_after_the_rewrite_is_refused` | `'PLANTED\nTAMPERED\n' == 'genuine\ngenuine-pre\n'`; `'1777' == '700'`; `DID NOT RAISE` | `7136590`: the copy that runs has every `/tmp/` replaced by `./scratch-XXXX/` (a `mkdtemp` dir, 0700, inside the work dir, removed afterwards; cwd is the work dir), and is refused if `/tmp` is still named; the download in `raw/` is never edited |
| 2 | The toolkit subprocess got the whole `os.environ` (which may hold `CLAUDE_CODE_OAUTH_TOKEN`) | `test_the_toolkit_gets_a_minimal_environment` | `'secret=s3cre...s3cret lc=C' == 'secret=absen...absent lc=C'` | `7136590`: PATH, HOME, `LC_ALL=C`, TMPDIR (the scratch dir) only |
| 3 | `run_toolkit` never checked the toolkit against `scripts/SHA256SUMS.expected` (only `fetch.sh` did) | `test_a_tampered_toolkit_file_is_refused[calc1.c]`, `[dolegal10eval]`; `test_the_toolkit_is_refused_without_the_pinned_digests`; `test_the_pinned_digests_are_found_in_the_repo` | `DID NOT RAISE` (x3); `AttributeError: ... no attribute 'EXPECTED_SUMS'` | `7136590`: each file is read once, its sha256 checked against the pinned digest, and those same bytes written to the work dir; a mismatch or a missing digests file is refused (`ToolkitRefused`, names and counts only) |
| 4 | `fetch.sh` left files that failed verification in `raw/` under their real names | `test_fetch_moves_a_file_that_fails_its_digest_out_of_raw[seed.csv]`, `[calc1.c]` | `assert not True` (the file still in `raw/`) | `36929fa`: each failing file is moved to `raw/rejected/`, after `SHA256SUMS` is written; still exit 1; a rerun fetches it again |
| 5 | README: the claude-pilot note's sync line (`--extra claude --extra dense --extra track`) drops `dev`, so a later `uv run pytest` fails | `test_readme_claude_extras_keep_dev` | `assert ('--extra dev' in ...)` | `cd0e140` |
| R1 | Desk review (history lens): `cull bm25` reached the refusal only after the index build and scoring, as a traceback | `test_bm25_refuses_a_tampered_toolkit_before_any_work` | `FileNotFoundError` (qrels read first, on both `f7b00ef` and `db1f87e`) | `9da6d8d`: the digest check runs first and exits with the refusal's message |
| R2 | Desk review (history lens): after a `.gz` failed its digest, the earlier decompressed `raw/qrels.t10legallearn` stayed in `raw/` under its real name | `test_fetch_removes_the_decompressed_qrels_when_a_digest_fails` | `assert not True` (on `db1f87e`) | `b432532`: the failure branch removes the decompressed qrels (it is re-made from the verified `.gz` on the next good run) |

The round-4 guard `test_fetch_never_decompresses_an_unverified_gz` asserted the earlier decompressed
qrels was kept as it was; R2 changes that on purpose, and the guard now asserts that no decompressed
qrels is left and the bad `.gz`'s content appears nowhere in `raw/` (`5c62af9`). It failed on
`b432532` with its old assertion (the suites of job `b432532`: 1 failed), then passed on `5c62af9`.

Desk-review items not changed, with the reason (none scored 80 or more):
- `fetch.sh` (bug-scan lens, confidence ~25): if a pinned file is missing outright while another
  fails, the `sha256sum` listing exits nonzero under `pipefail` before the rejected/ move, leaving the
  failing file in place. The download loop re-fetches any missing or empty file first, so the case
  needs a file deleted between the download loop and the check; the script still exits nonzero.
  Pre-existing line.
- A stale `.table` from an earlier good run survives a later failed toolkit run in the same work dir
  (bug-scan lens, ~15): `cmd_bm25` doesn't catch the error, so it never reads the table.
- The comment on the rewrite said the `mkdtemp` name is "letters, digits and _" (comments lens, ~10):
  it also has `-` (the prefix); corrected in `9da6d8d`.
- The test file's docstring cites this round in `fixes.md` (comments lens): this section.

Gate block on the final diff `6367b74..4d465c8`: the desk review above. The claude-security diff scan
was NOT run: it needs the Workflow tool, which the fixing agent (a subagent) does not have; the desk runs it.

## Round 6 run summaries

Red (tests as at `5c62af9`, against `f7b00ef`'s code):
```
FAILED tests/test_fixes_round6.py::test_planted_tmp_files_are_never_used
FAILED tests/test_fixes_round6.py::test_scratch_dir_is_private_and_inside_the_workdir
FAILED tests/test_fixes_round6.py::test_a_script_still_naming_tmp_after_the_rewrite_is_refused
FAILED tests/test_fixes_round6.py::test_a_tampered_toolkit_file_is_refused[calc1.c]
FAILED tests/test_fixes_round6.py::test_a_tampered_toolkit_file_is_refused[dolegal10eval]
FAILED tests/test_fixes_round6.py::test_the_toolkit_is_refused_without_the_pinned_digests
FAILED tests/test_fixes_round6.py::test_the_pinned_digests_are_found_in_the_repo
FAILED tests/test_fixes_round6.py::test_the_toolkit_gets_a_minimal_environment
FAILED tests/test_fixes_round6.py::test_fetch_moves_a_file_that_fails_its_digest_out_of_raw[seed.csv]
FAILED tests/test_fixes_round6.py::test_fetch_moves_a_file_that_fails_its_digest_out_of_raw[calc1.c]
FAILED tests/test_fixes_round6.py::test_readme_claude_extras_keep_dev
FAILED tests/test_fixes_round6.py::test_bm25_refuses_a_tampered_toolkit_before_any_work
FAILED tests/test_fixes_round6.py::test_fetch_removes_the_decompressed_qrels_when_a_digest_fails
13 failed in 2.14s
```

Red, the two desk-review tests against `db1f87e`'s code:
```
FAILED tests/test_fixes_round6.py::test_bm25_refuses_a_tampered_toolkit_before_any_work
FAILED tests/test_fixes_round6.py::test_fetch_removes_the_decompressed_qrels_when_a_digest_fails
2 failed, 11 deselected in 1.96s
```

Green (`tests/test_fixes_round6.py` on `b432532`):
```
13 passed in 2.08s
```

# Round 7: the blind whole-tree review of 4d465c8, each test shown red, then green

Source: a blind whole-tree review of `4d465c8` (two findings), then three desk reviews of the fix
diffs (`4d465c8..8e4726f`, `8e4726f..366504f`, `366504f..41579c8`; the last, of `41579c8..8de2809`,
found no regression). Every test was committed before its fix (`392c390`, `f7d7153`, `9ec31b0`,
`e45d310`). Everything ran on specter-lid, job `job-cull-fix7-c25424f`, CI extras.

**Red runs:** `tests/test_fixes_round7.py` as at `c25424f` (52 tests) against the code before each fix:
`4d465c8`'s: 16 failed, 36 passed; `8e4726f`'s: 23 failed, 29 passed; `366504f`'s: 12 failed, 40
passed; `41579c8`'s: 8 failed, 44 passed (each later fix's own tests among the failures, the rest
guards or tests of other fixes). **Green:** 52 passed on `c25424f`.

| # | Finding | Test (tests/test_fixes_round7.py) | Red on the old code | Fix |
|---|---|---|---|---|
| 1 | `_kind` matched "429"/"529" as bare substrings and "auth" as a fragment: "TypeError at cli.js:4291:12", "read 1529 bytes", "Cannot find module author-utils" counted as limits or logins, so a repeated code crash stopped the queue (exit 4) | `test_a_code_crash_naming_429_529_or_auth_in_passing_is_other`; `test_a_repeated_code_crash_does_not_stop_the_queue`; `test_real_limit_and_login_messages_still_stop` (13 guards, passed before) | `AssertionError: TypeError at cli.js:4291:12` (x3); `{'new_calls': 5, ..., 'aborted': True}` (x3) | `12eff6a` |
| 2 | The dos2unix fallback ran `exec sed 's/\r$//'` without its arguments: `dos2unix FILE` left the file unconverted | `test_the_dos2unix_fallback_converts_files_in_place_and_stdin` | `b'a\r\nb\r\nc\r\nd\n' == b'a\nb\nc\nd\n'` | `8e4726f` |
| R1 | Desk review of `12eff6a`: text-only limit wordings ("Request failed with status code 429", "HTTP 429", "Error: 429", "error 529", "Too Many Requests", "rate_limit_error") and a string status no longer stopped; "Authorization failed", "Failed to authenticate" not auth | `test_text_only_limit_wordings_still_stop`; `test_a_limit_status_given_as_a_string_still_stops`; `test_authorization_wordings_are_auth` | on `8e4726f`: `cli_error:other == cli_error:429`, each wording returned `other` | `366504f` |
| R2 | Desk review of `366504f`: "rate_limit" and "authorization" matched inside crash text ("src/rate_limit.js", "(reading 'authorization')"); "statusCode: 429", `{"status":429}`, "HTTP/2 529" missed; a non-ASCII digit status crashed `int()` | the two crash tests (2 new cases each); 3 new wordings; `test_a_malformed_string_status_does_not_crash` | on `366504f`: 8 failed (rate_limit/auth returned for the crash text; `other` for the wordings; `ValueError`) | `41579c8` |
| R3 | Desk review of `41579c8`: standalone "rate_limit_exceeded", "rate_limited", "Missing Authorization header", "Please authenticate", "authorisation failed" no longer stopped | `test_standalone_rate_limit_and_authorization_words_still_stop`; `test_the_words_inside_paths_and_identifiers_are_not_stops` (guard) | on `41579c8`: 8 failed (`other`) | `8de2809` |

**How the real toolkit calls dos2unix** (the verified `dolegal10eval` in the box's download, read
only): one line names it, a single call used as a filter in a pipeline, no file arguments. dos2unix is
not installed on the box, so the fallback runs there, and its no-argument branch is the same
`exec sed 's/\r$//'` as before. The toolkit's behavior is unchanged, so BM25 and the NIST cross-check
were not re-run (last re-walk: `b432532`, `walkthrough.md`).

Desk-review items not changed, with the reason (none scored 80 or more):
- Sentence-final or quoted forms ("Please authenticate.", "Missing 'Authorization' header",
  `{"error":"rate_limit_exceeded"}`) are `other`, and a file named `rate_limit_error.js` counts as a
  limit (reviewer, pre-existing in the earlier fixes, ~30): the boundary rule that keeps paths and
  quoted identifiers out of the stops cannot tell these apart; the CLI's own wordings in the tests all
  classify. A missed stop costs failed calls, not a wrong result; a false stop is visible (exit 4).
- "Error: 429 files read" counts as 429 (~20): a count right after "error" is rare in CLI output;
  before round 7 any "429" counted.
- `401`/`403` in "status code 401" or "HTTP 401" are not auth (~40): pre-existing (round 4's
  `_AUTH_STATUS`); the CLI's login failures carry their own wording, which is caught.
- dos2unix options (`-q`) would be taken as file names (~15): NIST's script passes none.

Gate block on the final diff `4d465c8..c25424f`: the desk reviews above. The claude-security diff scan
was NOT run by the fixing agent (no Workflow tool in a subagent).
