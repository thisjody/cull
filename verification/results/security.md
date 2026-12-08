# Security scans and whole-tree reviews

claude-security (Claude Code plugin), high effort, run headless on the Linux box. The three reports follow verbatim. Whole-tree blind reviews: a fresh reviewer given only an export of the tree (no VERIFICATION.md or results), the claims and an attack list; summaries below.

## Whole-tree blind reviews

| Commit | Findings (confidence >= 60, or 70 from f7b00ef on) | Disposition |
|---|---|---|
| 7ed8369 | 8: README step order and a missing step; checksums written but never compared; qrels digest logged but not enforced; held-out gate on an incompletely judged round; non-atomic held-out labels; auth errors spending the usage check; vertex spec comment | fixed, round 3 (fixes.md) |
| d46b13d | 4: usage pause before limit exit; killed tuning round skipped by the held-out gate; stale decompressed qrels; auth classification | fixed, round 4 |
| d4cb9ac | 4: config not bound to judgments; held-out exit codes; plain-text stdout not classified; ledger before judgments file | fixed, round 5 |
| f7b00ef | none at 70+ | - |
| 4d465c8 | 2: error classifier matched digits and fragments; dos2unix fallback ignored file arguments | fixed, round 7 |
| c25424f | 1: error classifier over-matches words inside stack-trace paths | claim narrowed (DESIGN, VERIFICATION): heuristic, errs toward stopping (exit 4, nothing scored). Two unverifiable notes checked on the box: calc1.c/calc2.c have no /tmp and no fopen; dolegal10eval has no cd. |

---

## Claude Security results

- Scanned: `repo`
- Mode: Scan codebase
- Commit: `6367b7488ac256c459c4101eba2cd6fcabcf9b85`
- Branch: none (a detached checkout)
- Effort: `high`
- Report written: `2026-12-08T02:22:40+00:00`
- Researchers: 69 of 69 returned
- Findings: 1 (0 CRITICAL, 0 HIGH, 1 MEDIUM, 0 LOW)
- Verification status: **verified**

## Coverage

This was a whole-repository scan at high effort of commit 6367b74, a clean working tree. The repository has 65 tracked files. The scan asked for about 13 components of roughly 5 files each and kept at most 48. The inventory split the code into 12 components, and two researchers read each one:

- claude-judge: `src/cull/contenders/claude_judge.py`, `src/cull/topics.py`
- corpus-and-label-ingest: `src/cull/corpus.py`, `corpus_access.py`, `data.py`
- data-fetch-scripts: `scripts/`
- nist-toolkit-and-bm25: `src/cull/nist.py`, `src/cull/contenders/bm25.py`
- cli-orchestration-and-vault: `src/cull/cli.py`, `__main__.py`, `__init__.py`
- crossenc-gpu-job: `src/cull/contenders/crossenc.py`, `pipeline.py`, `chunking.py`, `token_lengths.py`
- vertex-container-build: `vertex/`
- ci-and-dependencies: `.github/workflows/`, `pyproject.toml`
- mlflow-tracking: `src/cull/track.py`
- leakage-guards-and-hybrid-freeze: `src/cull/hybrid.py`, `contenders/linear.py`, `contenders/dense.py`, `contenders/__init__.py`
- estimator-and-simulation: `src/cull/estimator.py`, `coverage.py`, `coverage_sim.py`
- committed-evidence-artifacts: `verification/results/`, `VERIFICATION.md`, `.gitignore`

Other researchers covered the files outside these components, the boundaries between components, and two whole-file reading packs of the tree. Another 41 researchers followed up places that earlier researchers had noted. All 69 researchers returned. Each directory on the scan's top-level list was scanned at least in part or deliberately set aside. Checked against the tracked files inside the components, all 40 of those files were read to a conclusion, and no researcher left any of them unaccounted for.

The inventory deliberately set these areas aside:
- `tests/`: unit, property and synthetic tests with fake data; not shipped or reachable by an attacker, and run in CI with a read-only token and no secrets.
- `uv.lock`: a generated dependency lockfile; the dependency policy was reviewed through `pyproject.toml`. Researchers only grepped it for locked versions and sources.
- `README.md`, `DESIGN.md`, `PREREGISTRATION.md`, `LICENSE`: prose documentation and the license, with no executable content.

By the researchers' own account, some code was outside what they could read. The `judge-kit` dependency (a pinned git commit) is not in the repository, so the vault, seal and ledger behavior that `cli.py` relies on, and how vault keys use document ids, was checked only at its call sites. The downloaded NIST toolkit (`dolegal10eval`, `calc1.c`, `calc2.c`) is not in the repository either. Its `/tmp` handling is known only from the `nist.py` docstring and the recorded walkthrough, and the one reported finding rests on that. Each researcher read files outside their own component only partly, as background.

An agent looked at the list of commits that read like past security fixes and named no area for a further look.

The panel finished in one verification run. Every candidate was judged, and no candidate was lost or left waiting.

From the scan's records:

- No follow-up researcher was sent to 1 of the places that researchers noted as possible flaws. The scan follows up at most 60, the gravest first, and nothing that its last research stage notes. Where, the gravest first: src/cull/cli.py:555. For a closer look, run a new scan of that code alone.

## Findings

### F1 — NIST toolkit is run with fixed, predictable /tmp paths for its compiled binaries and scratch files, so another local user can hijack /tmp/calc1 and /tmp/calc2 or tamper with /tmp/joined (MEDIUM, confidence medium)

**Impact.** Code execution as the operator's account. The process receives the operator's whole environment (env=dict(os.environ)), which includes CLAUDE_CODE_OAUTH_TOKEN if it is exported in the shell that runs the pipeline. Even without code execution, a pre-created writable /tmp/pre or /tmp/joined lets the other user change what the scorer reads. That alters the NIST recall cross-check (results/nist_check.json, MLflow nist.\* metrics) that the project's pass rule relies on, and the operator gets no warning.

**Where.** `src/cull/nist.py:69` in `run_toolkit` — CWE-377 (also CWE-494)

**Also reached at.** Each finding below can have a fix and preconditions of its own, and nothing has checked them against this finding's. The flaw can affect you if the preconditions of any one of them fit you.

- F12 — `src/cull/nist.py:68` — CWE-377, LOW: NIST toolkit is run with fixed, predictable scratch paths in shared /tmp (/tmp/calc1, /tmp/calc2), so a local user can plant the binary it runs
    - Fix (not verified): Do not let the toolkit use shared /tmp. Run a patched copy in workdir that replaces /tmp/ with a private directory from `mktemp -d` and adds `set -e`, or run it in a private mount namespace (for example `unshare -rm` with a tmpfs mounted on /tmp). At minimum, refuse to run if any of /tmp/calc1, /tmp/calc2, /tmp/pre or /tmp/joined already exists, and remove them afterwards. Pass the subprocess a minimal environment (PATH, LC_ALL, HOME) instead of os.environ so secrets such as CLAUDE_CODE_OAUTH_TOKEN never reach third-party code.
    - Preconditions: The scorer runs on a host where another, untrusted local user can write to /tmp; The victim runs `cull bm25`, which calls the NIST toolkit; The toolkit runs /tmp/calc1 and /tmp/calc2 from those fixed paths without checking their owner. The script is not in the repository; this is inferred from the nist.py docstring and the recorded gcc and error output

**What.** Untrusted source: any other local account on the Linux host where `python -m cull bm25` runs can create files in the shared world-writable /tmp. Sink: run_toolkit runs the downloaded dolegal10eval unchanged, and the module's own docstring says the script writes its scratch files to the fixed paths /tmp/calc1, /tmp/calc2, /tmp/pre and /tmp/joined. The first two names match the compiled calc1.c and calc2.c, which the script then executes. Nothing isolates /tmp: there is no private TMPDIR or mount namespace, and the script is used unmodified. If another user creates /tmp/calc1 first as their own 0755 file, the sticky bit stops the operator's gcc/ld from unlinking or overwriting it, so the compile fails. walkthrough.md records the script carrying on after errors (gzip failure, gcc warnings), and check=True only checks the final exit status. So the script would most likely execute the attacker's /tmp/calc1 as the operator. One step is unsettled: dolegal10eval is downloaded to \$CULL_DATA/raw and is not in the repository, so I could not read it. I could not confirm that it builds with `gcc -o /tmp/calc1` and runs the binary from /tmp, or that it never aborts on a compile failure. That rests on the module docstring and the recorded run, so confidence is MEDIUM. Also CWE-494: Untrusted source: dolegal10eval, calc1.c and calc2.c come from a third-party mirror (trec-legal.umiacs.umd.edu). The project distrusts that mirror enough to pin their digests in scripts/SHA256SUMS.expected and cross-check them against NIST. But only fetch.sh checks those digests, and when they do not match it exits 1 and leaves the rejected files in raw/ under their real names. The sink is run_toolkit, which copies raw/dolegal10eval and raw/calc\*.c and runs them with bash (and through them gcc) without comparing them to the pinned digests. cmd_bm25 hashes the same files into MLflow tags (cli.py:163, track.py:95-96) but never compares the hashes. Mitigation: cmd_bm25 first reads raw/qrels.t10legallearn (cli.py:156). fetch.sh writes that file only after all six digests match (fetch.sh:56-57), so a data directory that has never passed verification fails with FileNotFoundError before the toolkit runs. To reach the sink, an attacker needs three things: a malicious copy served by the mirror; a data directory that already passed verification once and then had a toolkit file deleted and fetched again (the ERROR text tells users to do this: 'delete them and fetch again'); and a user who runs `cull bm25` after fetch.sh exits 1 with 'dolegal10eval: FAILED'. The open point is that last step, which needs the victim to ignore an explicit error. Of the other files the lead names: cmd_parse streams an unverified tar into parquet without extracting to disk, and read_qrels/read_seed parse CSV with pandas. Those only bear on the integrity of the research data, not on code execution. readme.txt and t10legallearn-results.zip are never verified, but no code reads them.

**Exploit scenario.** User B on a shared Linux box places executables at /tmp/calc1 and /tmp/calc2 (mode 0755, owned by B) that copy the environment to B and then run the real computation. The operator runs `uv run python -m cull bm25`. dolegal10eval's gcc cannot write over B's /tmp/calc1, the script continues, and it runs B's /tmp/calc1 under the operator's uid and environment. B now has code execution as the operator and, if exported, the Claude OAuth token.

**Preconditions.**

- The bm25 command runs on a multi-user Linux host where an untrusted local account exists
- The attacker creates /tmp/calc1, /tmp/calc2 or /tmp/joined before or during the run
- dolegal10eval runs the binaries from /tmp and does not stop on compile errors (stated in the module docstring and consistent with the recorded run; the script itself is not in the repository)

**Fix (not verified).** Run the toolkit with a private /tmp, for example inside `unshare --mount --map-root-user` or bwrap with a tmpfs on /tmp, or with systemd-run -p PrivateTmp=yes. Alternatively, check the hash of the copied script, then rewrite its /tmp/ paths to a mkdtemp() directory inside workdir before running it. Pass a minimal environment (PATH, HOME, LC_ALL) instead of all of os.environ, so credentials never reach the third-party script. Also CWE-494: Have run_toolkit (or cmd_bm25) check the SHA-256 of dolegal10eval, calc1.c and calc2.c against scripts/SHA256SUMS.expected before copying or running them, and refuse on any mismatch. Also have fetch.sh move or delete files that fail verification, so raw/ only ever holds verified copies under their final names.

**Verification.** 2 of 2 verifiers confirmed the flaw.

## What was verified

**From the scan's records:** Reports that the researchers handed in: 27. Candidates (several reports can make one candidate): 15. Candidates confirmed by at least 2 verifiers: 2 (reported on their own: 1; listed under or merged into another finding: 1). Candidates left out since fewer than 2 verifiers voted to report them: 13. Candidates decided on two verifiers' votes, because those two settled the result: 15. If other text in this report gives a different count, use this one.

Researchers read the code and raise candidate findings. Independent verifiers then try to disprove each one from the code, one each on reachability, impact and defenses. Where two of them settle the result, a third vote is not needed, so 2 of 2 is a complete panel. The scan's agents are told to read the repository's code, and never to build, test or execute it. Take each finding as derived from reading, not as demonstrated.

The lens verifiers' votes do not confirm the text under Impact, Exploit scenario, Preconditions or Fix.

## Context for this scan

- This scan was given: `your note`.
- A wrong or outdated statement in what this scan was given can lower a flaw's severity, or keep the flaw out of the report.

---

## Claude Security results

- Scanned: `repo`
- Mode: Scan changes
- Commit: `4d465c8af231503fbd4199ef2cb874c93a5315ce`
- Branch: none (a detached checkout)
- Base: `6367b74`
- Effort: `high`
- Changed files: 7
- Changed lines: 319
- Report written: `2026-12-08T04:41:23+00:00`
- Researchers: 5 of 5 returned
- Findings: 0 (0 CRITICAL, 0 HIGH, 0 MEDIUM, 0 LOW)
- Verification status: **verified**

## Coverage

This scan reviewed a change, not the whole repository: the 10 commits since `6367b74` on a detached checkout (7 changed files, about 319 lines). The changed files were reviewed as a single group:

- change: `DESIGN.md`, `README.md`, `scripts/fetch.sh`, `src/cull/cli.py`, `src/cull/nist.py`, `tests/test_fixes_round4.py`, `tests/test_fixes_round6.py`

Five researchers read the change, and all five returned. One worked outward from the changed lines and looked for every kind of vulnerability. The other four each read the changed files through one lens: injection and input handling, authentication and authorization, memory and unsafe operations, and cryptography and secrets. The researchers were asked for `xhigh` effort, although the model's runtime may apply its own. They proposed no candidates, so the panel had nothing to judge in its single verification run.

`scripts/SHA256SUMS.expected` and `src/cull/contenders/claude_judge.py` are not changed in this range, so they are not part of this review. The new digest check reads `scripts/SHA256SUMS.expected` and the researchers could follow that read, but neither file was reviewed as changed code. This review does not cover a flaw that the change takes no part in; a scan of the codebase would report such a flaw. No candidate was set aside as real but older than the change.

## Findings

None.

## What was verified

**From the scan's records:** Candidates: 0. If other text in this report gives a different count, use this one.

Researchers read the code and raise candidate findings. Independent verifiers then try to disprove each one from the code, one each on reachability, impact and defenses. Where two of them settle the result, a third vote is not needed, so 2 of 2 is a complete panel. The scan's agents are told to read the repository's code, and never to build, test or execute it. Take each finding as derived from reading, not as demonstrated.

---

## Claude Security results

- Scanned: `repo`
- Mode: Scan changes
- Commit: `c25424fe65c240b99835e1c8aa1d2fbc822d54a3`
- Branch: none (a detached checkout)
- Base: `4d465c8`
- Effort: `high`
- Changed files: 9
- Changed lines: 482
- Report written: `2026-12-08T06:14:12+00:00`
- Researchers: 4 of 4 returned
- Findings: 0 (0 CRITICAL, 0 HIGH, 0 MEDIUM, 0 LOW)
- Verification status: **verified**

## Coverage

This scan reviewed a change, not the whole repository: the 13 commits since `4d465c8`, on a detached checkout. That is 9 changed files and about 482 changed lines. A flaw that the change has no part in is outside this review and is left to a scan of the codebase.

The changed files were reviewed as one group, "change":

- `README.md`
- `VERIFICATION.md`
- `src/cull/contenders/claude_judge.py`
- `src/cull/nist.py`
- `tests/test_fixes_round7.py`
- `verification/results/fakes_red.md`
- `verification/results/fixes.md`
- `verification/results/suite.txt`
- `verification/results/walkthrough.md`

All 4 researchers that were sent returned. Three read the changed files, each for one category: injection and input handling, authentication and authorization, and cryptography and secrets. The fourth worked outward from the changed lines and looked for every kind of vulnerability. The researchers were asked to work at the `xhigh` effort level. This is the effort that was requested, not one that was measured, because the model's runtime may apply its own.

No researcher in the "change" group, and not the researcher working outward from the change, was asked about memory-safety bugs. The workflow made this decision from the changed files' extensions alone, before the researchers were briefed, because it took all of the code to be in managed languages.

The researchers proposed no candidates, so the panel had nothing to judge. It took 1 verification run. No candidate was lost, held back for a later run, or judged real but older than the change. The whole-tree completeness check applies only to a scan of the codebase, so it did not run on this change.

## Findings

None.

## What was verified

**From the scan's records:** Candidates: 0. If other text in this report gives a different count, use this one.

Researchers read the code and raise candidate findings. Independent verifiers then try to disprove each one from the code, one each on reachability, impact and defenses. Where two of them settle the result, a third vote is not needed, so 2 of 2 is a complete panel. The scan's agents are told to read the repository's code, and never to build, test or execute it. Take each finding as derived from reading, not as demonstrated.
