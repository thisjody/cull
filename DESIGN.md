# Design: what exists now

Status 2026-12-07: everything in the plan is built and has run: the data,
tracking and scorer, BM25, dense (truncated and chunked), linear, the PyTorch
fine-tune, Amendment 1, Claude (pilot, tuning rounds, the sealed held-out
check, the test-sample run) and the hybrid. The results are in README.md;
VERIFICATION.md says what was checked and on which commit.

## The question

For TREC 2010 Legal Track learning-task requests 206, 201 and 202: if a reviewer
reads a contender's top 20,000 documents (3% of 685,592), what share of the
relevant documents do they find? Every number comes with a 95% interval.

## Data (`cull.data`, `cull.corpus`, `cull.coverage`)

- **Corpus.** `edrmv2txt-v2.tar.bz2` holds one text file per document, at
  `<custodian>_xml.zip/text_NNN/<DOCID>.txt`. `cull parse` streams it into
  `corpus.parquet` (docid, text, nbytes). There are 685,592 documents: 455,449
  messages and 230,143 attachments (`<msgid>.<n>`), 10,940 of them empty. The
  text totals 4.0 GB.
- **Judgments** (`qrels.t10legallearn`): `TOPIC:DOCID STRATUM LABEL`, one row
  per document per topic.
  - STRATUM is one of 100, 1000, 10000, 1000000: the pool depth at which a 2010
    run first retrieved the document, with 1000000 meaning the rest of the
    collection.
  - LABEL is -1 (not sampled), 0 or 1.
  - The reader refuses any other value.
- **Seed set** (`seed.csv`): `DOCID_2009,TOPIC,LABEL,DOCID`.
  - DOCID is the 2010 id; DOCID_2009 is the 2009 id, whose attachments carry an
    `_<md5>` suffix.
  - LABEL is one of 1, 0, -1, -2. The 0/1 rows match Table 2 of the 2010
    overview exactly. The -1 and -2 rows (206: 10; 201: 40; 202: 54) are not
    counted there, and no published guideline defines them. They are never used
    as labels.
  - Some DOCIDs repeat, because several 2009 documents matched one 2010
    document. Repeats with the same label collapse to one row; DOCIDs labelled
    both 0 and 1 (206: 2, 202: 4) are dropped from training.
- **Coverage.** Every qrels id, every judged id and every seed id for the three
  topics resolves to a corpus document, so nothing is missing.
  - The seed ids that overlap the judged set number 19 (206), 162 (201) and
    387 (202).
  - `$CULL_DATA/coverage.json` holds the per-stratum counts.

- **Token lengths** (`cull token-lengths`, `cull.token_lengths`). The share of
  documents longer than 512 tokens under the `cross-encoder/ms-marco-MiniLM-L-6-v2`
  tokenizer: for the document alone, and with the request in front, as a
  cross-encoder sees it. Counts are given for the collection, each seed set and
  each scored set, in `$CULL_DATA/token_lengths.json`.

## Requests (`cull.topics`)

The query is the numbered request paragraph from the 2009 Complaint J (the
2010 learning task reused topics 201 to 207). It excludes the complaint's
narrative and definitions, including definition 10 ("Prepay Transactions"),
which glosses 201. The source URL is in the module.

## Estimator (`cull.estimator`)

Each contender scores only a topic's **scored set**: its judged documents (about
2,720) minus every seed document for that topic.
- A judged document in stratum s weighs `w = rows(s) / judged(s)`, computed
  from the full judged sample before seed documents are dropped, so weighted
  sums such as R_hat stay unbiased domain estimates over the non-seed documents.
- `R_hat = sum(w * rel)`.
- Documents are ordered by score descending, with ties broken by docid
  ascending (the same rule as the full run file).
- A document's estimated rank is the running sum of w, and
  `recall@k = sum(w * rel, est_rank <= k) / R_hat`, clamped to [0, 1].
- Estimated ranks are sums of rational weights taken in floating point, so a
  rank equal to k can round to either side of it. Every path (point estimate,
  single and paired bootstrap, what-if) compares ranks with k(1 + 1e-12)
  through one function (`_copies_inside`), so exact ties count as inside and
  all paths agree on any resample.
- The interval is a seeded stratified bootstrap: 2,000 replicates, each
  resampling within each stratum, and the 2.5th and 97.5th percentiles.

The interval covers the sampling of the judged documents. It does not cover
assessor error, or the randomness in a contender's own training.

### Comparing two contenders (Amendment 1, PREREGISTRATION.md)

- **Paired difference** (`paired_difference`). One stratified resample is drawn
  as a count of copies per scored document, then ranked by each contender; the
  difference recall_A - recall_B per replicate gives a percentile interval
  (2,000 replicates, seed 0). A beats B when the interval's lower end is above 0.
  A side may be several runs (training seeds); its recall is then their mean per
  replicate. The single-contender bootstrap turns each of its resamples into
  the same copy counts and the same arithmetic; a property test checks both
  against a brute-force expansion.
- **Bulk what-if** (`bulk_what_if`). Recall if stratum 1,000,000 held its exact
  one-sided 95% Clopper-Pearson bound of relevant documents (the rule of three
  at zero), spread over the bulk in proportion to weight.
- **Coverage simulation** (`cull.coverage_sim`). Simulated lakes with the real
  stratum sizes and judged counts and known truth, two ranking shapes
  (2010-shaped and unpooled), three bulk rates; it reports how often the
  single-contender and paired intervals contain the truth.
- `cull compare` writes `results/compare.json`: single estimates, the paired
  differences, the what-if rows and the pre-registered H1 and H4 readings.

### NIST's estimator, for comparison (`cull.nist`)

`dolegal10eval` needs the full ranking. For each stratum, it multiplies the
judged relevant fraction among that stratum's documents in the top i by the
true count of that stratum's documents in the top i. Ours has to estimate that
count from the sample. The cross-check sends the same BM25 scores through both.
The toolkit runs only if its three files match `scripts/SHA256SUMS.expected`;
the copy that runs has its fixed `/tmp/` scratch paths pointed at a private
(0700) directory inside the work directory, and gets a minimal environment.

## Contenders (`cull.contenders`)

All settings were fixed before scoring, and nothing was tuned on test results.

- **BM25** (`bm25s` 0.3, Lucene variant, k1=1.5, b=0.75, English stopwords,
  Snowball stemmer). One index covers all 685,592 documents, each truncated to
  100k characters, which affects 5,114 documents. The full ranking feeds NIST's
  toolkit; the scored-set scores are lookups into it.
- **Dense** (`BAAI/bge-small-en-v1.5`, sentence-transformers, CPU).
  - Documents are truncated to the model's 512 tokens; that is, only the first
    512 word pieces are read.
  - The query carries the model card's retrieval instruction.
  - Score: cosine similarity.
  - Only the scored sets are embedded (7,378 distinct documents).
  - The model revision is logged.
- **Dense, chunked (post-hoc; a change made after seeing the first H4 result).**
  The same model over each document's windows (below), taken as character
  spans and embedded without the request; a document scores its best window.
- **Linear.** TF-IDF (fitted on the training documents only, sublinear tf,
  English stop words), then logistic regression (C=1, `class_weight=balanced`,
  liblinear; each document truncated to 100k characters). It trains on the
  topic's 0/1 seed documents only; `fit` refuses any other id.

- **Cross-encoder** (`cull.contenders.crossenc`, `pipeline.crossenc_topic`).
  `cross-encoder/ms-marco-MiniLM-L-6-v2`, one model per request, fine-tuned on
  the request's 0/1 seed documents in a hand-written PyTorch loop:
  - windows from `cull.chunking`: 512 tokens including the request and special
    tokens, 25% overlap, at most 16 per document, documents cut to 100k
    characters;
  - max-pooling over windows: every window is scored without gradient (eval
    mode) to find the best one, which is run again in train mode for the loss
    (BCE with logits, pos_weight = negatives/positives per document);
  - AdamW lr 2e-5, weight decay 0.01, batch 16 documents, linear warmup over
    the first 10% of steps, then constant;
  - pass count 1-4 by repeated stratified 5-fold CV (5 repeats, random_state 0;
    CV models use training seed 0), AUC, fewest passes within one standard
    error of the best; then training seeds 0-4 on the full seed set, and a
    first-window-only variant (seed 0, same pass count);
  - every model is trained before any scored document's text is read;
    `check_ids` refuses non-seed training ids and seed ids in the scored set.
  - It runs as `cull crossenc-prep` (writes the seed rows, scored ids and those
    documents' text to a work directory), `cull crossenc-run` (a rerun keeps
    finished CV folds, keyed by their inputs, and finished requests; the seed
    models are retrained) and `cull crossenc-report` (estimates and MLflow). No
    code deletes the work directory's text: whoever runs the job deletes
    `in/texts.parquet` by hand when it is done. `crossenc-run` refuses to start
    without the code sha (`CULL_GIT_SHA`), which keys the CV cache, and records
    an attempt ended by SIGTERM (spot preemption); a SIGKILL leaves no record,
    so the job's billed time is read from Vertex. On a GPU it
    runs as a Vertex AI custom job from `vertex/Dockerfile`: the same lock, with
    torch at the same version from PyTorch's CUDA index, TF32 matmuls on, and
    the model revision baked in. GPU arithmetic is not bit-reproducible.

- **Claude** (`cull.contenders.claude_judge`). One headless `claude -p` call
  per document, on the Claude subscription, in a fresh empty directory with
  judge-kit's lockdown flags (no tools, MCP servers, settings or saved
  session). `--system-prompt` replaces Claude Code's own prompt with the rubric,
  the request and, for 201, Complaint J's definition of Prepay Transactions
  (paragraph 10). Model `claude-sonnet-5-5`, effort `low`; a reply reporting
  another model is an error. The document goes on stdin, cut where the
  cross-encoder stops reading (16 windows).
  - **Rubric v1** (round 0 of tuning): Complaint J's wording (Volteron
    Corporation, paragraph 8's "defendant", one line that in this collection the
    Company is Enron). The reply holds a JSON object {"likelihood": 0-100,
    "reason"}; prose or a code fence around it is tolerated, anything else is an
    error, never a guess. Ranking runs on the likelihood; yes/no for agreement is
    likelihood >= 50. The pilot's draft (v0) format {responsive, confidence} is
    accepted only for the pilot.
  - Reasons stay in the private judgments files beside the data, never in logs,
    MLflow or the repo. The pilot's MLflow run logs the pilot's document ids (no
    text), as the pilot brief asked.
  - **Judgments files** (`judge_many`): one JSON line per call, appended and
    fsynced as it lands (a torn last line is ended before appending); a rerun
    skips keys with an error-free judgment and retries the rest; a failed call is
    recorded as an error category and the run goes on; after 8 rate-limit,
    usage-limit or authentication errors in a row the queue stops. An
    authentication error is an API status of 401 or 403 (structured, or as
    "API Error: 401"/"status 403" in the error text), or the CLI's own words for a failed
    login ("Invalid API key", "/login", "Not logged in", unauthorized,
    forbidden, auth); a message that also names a rate or usage limit counts
    as the limit. When the CLI exits nonzero without a JSON reply, its stdout
    and stderr are classified together. This classification reads the
    wording of an error, so it is a heuristic: a crash whose text happens to
    contain one of these words (a stack frame in an `auth/` or `oauth.js`
    module, say) can be read as a login or limit error. It errs toward
    stopping: the queue stops early with exit 4 and nothing is scored. The
    recorded error categories in the judgments file show which it was. In `claude-run` each record carries
    the config hash (rubric, model, effort, flags, round), and a key counts as
    judged only under the current config: after an edit, a tuning round is
    judged again, and a tuning record without a hash (written before records
    carried one) counts as not judged; held-out and test records without a
    hash still count, since the vault ties those phases to one frozen config.
  - **Sealed split (judge-kit, pinned commit).** Per request, the 0/1 seed
    documents split 60/40 into tune and held-out (seed 1, stratified by label);
    the held-out ids are sealed by hash before any prompt runs. A rerun checks
    the sealed split rather than resealing.
  - **Pilot** (`cull claude-pilot`, plan step 9): 50 tune-split documents,
    spread over request and label, each judged twice, 4 calls at a time; wall
    time, errors, tokens, self-agreement and label agreement (Wilson), and a
    projection. Tokens: the CLI caches the prompt, so a call's prompt is input +
    cache creation + cache read; the CLI's overhead (a measured baseline call)
    is subtracted (no API key on lid for the token-counting endpoint). What
    remains (`doc_tokens`) is rubric, request, definition and document together.
    The full-lake cost is a ceiling: seed documents run longer than the lake's.
  - **`cull claude-run`**, one phase per invocation, each resumable:
    - `--phase tune --round N`: the fixed tuning sample (per request, up to 150
      relevant and 150 not-relevant tune documents, seed 20261203) with round
      N's rubric; rounds 1-3 are recorded as judge-kit tuning rounds, after the
      round's judgments file is created (so a round in the ledger is always a
      started round to the held-out check). Agreement,
      recall, specificity (Wilson), kappa and AUC per request.
    - `--phase heldout --round N`: refuses while any tuning round was started
      (its judgments file exists) without a results file that parses (results
      files are written atomically), has documents
      without a judgment, or has results recorded for a config other than that
      round's current one; and any N but the pre-registered pick
      (best mean per-request balanced accuracy, ties to the earlier round);
      freezes it, judges every held-out document, opens the sealed set once and
      keeps its labels, written atomically after each open. If a run dies
      between an open and that write, or the labels file does not parse, a
      rerun takes the labels from the vault's own record of the set it opened
      for that config, after checking the ledger and the sealed hashes. Exit 4
      means a limit or a failed login stopped the judging, exit 5 that some
      held-out documents still have no judgment; either way nothing is opened,
      and a rerun resumes.
    - `--phase test --round N`: needs every vault opened for that config, the
      hybrid's bands frozen, and the qrels file byte-identical (sha256) to the
      one recorded when they were frozen; otherwise it exits nonzero before any
      call. Each invocation without `--past-usage-check` may make up to
      1,000 calls less the error-free judgments already on file; when it has
      made them all and documents remain, it pauses with a `== usage-check`
      line and exit 3, and carries on only with `--past-usage-check`. Exit 4
      means a limit or a failed login stopped it (checked first, so a stop
      never reads as the pause), exit 5 that some documents still have no
      judgment; a rerun resumes either way.
- **Hybrid** (`cull.hybrid`; `cull linear-full`, `cull hybrid-freeze`,
  `cull hybrid`). The linear model scores the whole collection and ranks it
  without the request's seed documents (they are outside the estimator's
  population). The 5% band is ranks 2,861-37,140 (34,280 documents, centred on
  the 20,000 cut); the 10% band is ranks 1-68,559 (clipped at rank 1). Inside a
  band Claude's likelihood orders the documents, ties by the linear order;
  outside it the linear order stands. The bands are frozen by hash before any
  test judgment, with the sha256 of the qrels file beside them; `cull hybrid`
  refuses qrels that differ from that digest (a record frozen before the digest
  existed still scores). The hybrid reuses Claude-alone's test judgments.

- **`cull claude-scores`** turns the test judgments into Claude-alone's scores
  (the likelihood) and its recall@20k; it refuses while any scored document
  has no error-free judgment. `cull hybrid` reads those judgments for each
  frozen band, and `cull compare` pairs Claude alone and both bands against
  linear, BM25 and the PyTorch mean, with the H2 and H3 readings.

## Tracking (`cull.track`)

MLflow, in a SQLite file at `~/scratch/cull/mlruns/mlflow.db`. MLflow 3 refuses
the plain directory store. Each run records:
- parameters (including the bootstrap reps, seed and level) and the git sha;
- the sha256 of each input file (qrels, seed, corpus.parquet, and for BM25 the
  three NIST toolkit files);
- for BM25, the all-judged estimate and NIST's recall@20k per topic;
- recall@20k with its interval per topic, plus R_hat and n;
- wall time, and cost estimated as wall hours x $0.38, the on-demand
  n1-standard-8 rate.

Runs added for Amendment 1 and the cross-encoder:
- `compare-paired` hashes every score file it reads (`sha256.scores.<name>`),
  logs each contender's recall, the paired differences with intervals, the
  what-if rows and the number of cross-encoder seeds scored. H1 is read only
  when all 5 seeds are scored. A contender with no saved scores is skipped and
  named on stderr.
- `coverage-sim` logs the coverage rate per request, bulk rate and interval.
- `dense-chunked` logs window counts and the share of documents over the cap.
- `crossenc` hashes the job's inputs and its outputs (scores and info per
  request), logs the CV table and choice, each run's recall, every job
  attempt's settings and its total wall time and cost (failed attempts
  included; the machine's rate is passed in).

It never logs text. Scoring runs log no document ids; the Claude pilot logs
its pilot ids.

## Tests

- `test_estimator.py`: hand-computed recall, ties, weights, the perfect,
  inverted and random fakes on synthetic data.
- `test_leakage.py` (hypothesis): no seed document is ever in its topic's scored
  set, and training reads text for seed ids only.
- `test_smoke.py`: a tiny synthetic corpus, end to end, through parse, BM25,
  linear, the estimator and the run-file writer.
- `test_formats.py`: the format checks.
- `test_pass_rules.py` (marker `data`): the step-4 pass rules on the real data,
  written before any run. Rule (b) failed as written on 201 and 202 and is
  kept as written; `test_b2` was added after that failure and is labelled
  post-hoc.
- `test_track.py`: what an MLflow run records (most runs log no document ids;
  the Claude pilot logs its 50 ids, never text).
- `test_paired.py`: copy-count recall equals the sorted expansion (property);
  paired verdicts on fakes; the what-if row hand-computed.
- `test_coverage_sim.py`: the simulation is seeded and reports rates.
- `test_chunking.py`: windows cover each document up to the cap (property).
- `test_claude_judge.py` (fake CLI only): the argv (system prompt replaced,
  tools off, model and effort pinned, document on stdin), strict reply
  parsing, prompt tokens including the cached parts, the pilot never drawing a
  held-out id (property), stratification, the vault seal and its reuse check,
  and no document text or reason in anything the pilot returns.
- `test_claude_run.py` (fake CLI, synthetic data): the tune, heldout and test
  phases end to end, the judge-kit round count, the selection rule, the spent
  set, the frozen bands, the usage pause and what the test run hashes.
- `test_property_estimator.py` (hypothesis; `--hypothesis-profile=gate` runs
  2,000 examples each): on synthetic collections with known truth, the estimate
  equals a brute-force recall when every document is judged; R_hat is unbiased;
  recall is in [0, 1] and never falls as k grows; the paired difference is the
  difference of recalls on the same resamples, each checked against a
  brute-force expansion, and its verdict comes from the interval. Recall itself
  is not unbiased; three known limits are pinned as strict xfails (Known limits).
- `test_compare.py`: what `compare` hashes, when H1 is read, the Claude and
  hybrid pairs, and the H2 and H3 readings recomputed from their own rules.
- `test_hybrid.py`: the band numbers, the hybrid order restricted to a sample
  (property), seed documents out of the linear ranking, the freeze.
- `test_crossenc.py` (needs torch; a tiny offline BERT): max-window scoring,
  the schedule counts, seeded training, the one-SE rule, and the leakage
  property: training reads text for seed ids only, and before any scored text.

CI (`.github/workflows/ci.yml`) runs everything except the `data` tests, with
CPU torch installed so the cross-encoder's leakage tests run.

## Known limits

- One BM25 configuration and one query formulation per request, both untuned.
- The truncated dense row reads only each document's first 512 tokens; the
  chunked rows read at most 16 windows (about 6,000 words).
- The intervals are wide (about ±0.15 to 0.25 recall), because the rest of the
  collection outside the pools is sampled at roughly 1 in 1,100. One relevant
  document there carries about 1,100 documents' weight. On 202, one such
  document is 22% of R_hat.
- An estimated rank moves in steps of a judged document's weight, so recall at
  a budget near one weight is coarse (a budget below one weight can find
  nothing). At k = 20,000 the largest weight is about 1,100.
- recall@k is a ratio of weighted sums over estimated ranks, and it is not
  unbiased. Where relevant documents crowd the cut it runs low. Synthetic
  cases, mean over stratified samples: 0.103 against a true 0.200 (5 relevant
  among 200, half judged, k = 21); 0.909 against 0.975 (40 relevant among 236,
  a quarter judged, packed at k = 40.5). Both are pinned as strict xfails in
  `tests/test_property_estimator.py`.
- The single-contender and paired intervals are nominal 95%: the coverage
  simulation found 64.8-93.6% (single) and 63.0-94.0% (paired) for
  2010-shaped rankings (README, Results).
- Seed labels -1 and -2 are undocumented and are excluded both from training
  and from scoring.
