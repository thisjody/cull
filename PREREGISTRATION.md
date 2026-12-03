# Pre-registration

The hypotheses and comparison rules for this study, with every change to them
dated and explained. The original plan lives in the desk's planning notes
(TALK.md, 2026-12-01); this file copies what binds the results.

## Hypotheses (verbatim from the plan, written before any run)

The contenders they refer to: (1) keyword search (BM25); (1b) dense retrieval
(vectors), "the request and each document embedded, scored by similarity";
(2) a linear model trained on each request's labelled seed documents;
(3) a small model fine-tuned in PyTorch with a hand-written training loop;
(4) Claude alone; (5) the hybrid.

- **H1:** the PyTorch model does not beat the linear model on at least 2 of the 3 requests (Goldilocks, tested on Enron).
- **H2:** Claude's lead over the linear model is biggest where labels are scarcest (206) and smallest where they're plentiful (202).
- **H3:** the hybrid lands within Claude-alone's range at 10% or less of Claude-alone's full-lake cost.
- **H4** (of contender 1b, dense retrieval): it does not beat BM25 at the 3% cut on at least 2 of 3 requests (BEIR found BM25 hard to beat out of domain).

Each comes out held, failed, or not shown.

## The original comparison rule

From the plan: "One approach 'beats' another only when the ranges don't
overlap; otherwise it's a tie." That is, A beats B only when A's 95% interval
for recall@20k lies wholly above B's.

## Amendment 1 (2026-12-02, approved by Jody)

**When it was made.** After the BM25, dense (truncated) and linear results were
seen, and before the PyTorch model or Claude ran. It was proposed by the desk at
checkpoint 1 and approved by Jody on a voice call on 2026-12-02. This file was
committed before any scoring run that uses it.

**Why.** Overlapping intervals are a weak test: two contenders whose intervals
overlap can still differ clearly, because most of each interval's width comes
from the same judged documents. The checkpoint-1 results also showed that the
unpooled bulk of the collection (stratum 1,000,000) holds 0, 0 and 1 judged
relevant documents per request, so contenders unlike the 2010 systems may be
under-credited, and their intervals may be too narrow.

### (i) The paired-difference rule (replaces the original rule)

A beats B on a request when the 95% interval of the **paired difference**
recall_A@20k − recall_B@20k excludes 0 (lower end above 0). B beats A when the
upper end is below 0. Otherwise it is a tie.

- The difference is bootstrapped on the same resamples for both contenders:
  2,000 replicates, seed 0, stratified (each stratum's scored documents
  resampled with replacement, same count), percentile interval (2.5th and
  97.5th). A replicate is drawn once as a multiset of documents and then ranked
  by each contender's scores (score descending, ties by docid ascending).
- Replicates in which the resample holds no relevant document are dropped, as
  in the single-contender bootstrap.
- Single-contender intervals keep the existing method (`bootstrap_recall`).
- **H1** is read per request as the paired difference of the PyTorch model's
  **mean recall over its 5 training seeds** minus the linear model's recall, on
  the same resamples (for each replicate, the mean over seeds of each seed's
  recall, minus linear's). Each seed's own paired difference against linear and
  BM25 is reported beside it. H1 holds if PyTorch does not beat linear on at
  least 2 of the 3 requests.
- **H4** is read per request as dense minus BM25. The pre-registered reading is
  the truncated dense row; the chunked dense row (below, change B) is reported
  beside it and labelled post-hoc.

### (ii) The bulk "what if" row

For each contender and request, the recall it would have if stratum 1,000,000
held its plausible maximum of relevant documents:

- Let n_b be the scored documents in stratum 1,000,000, r_b the judged relevant
  among them, and N_b their estimated population (the sum of their weights).
- The upper bound on the stratum's relevant share is the exact one-sided 95%
  Clopper-Pearson bound, p_U = Beta⁻¹(0.95; r_b + 1, n_b − r_b). At r_b = 0
  this is 1 − 0.05^(1/n_b), the rule of three (about 3/n_b).
- The bulk then holds U = p_U × N_b relevant documents, replacing its sample
  estimate. They are spread over the bulk in proportion to weight: the
  contender finds U × f, where f is the share of the bulk's weight that sits
  at estimated rank ≤ 20,000 in the contender's ranking.
- What-if recall = (found outside the bulk + U × f) / (R̂ outside the bulk + U).

It is a sensitivity row, not a result: it shows how much each contender's
recall leans on the bulk being nearly empty.

### (iii) The synthetic-lake coverage test

Simulated collections with the real stratum structure and known truth, to
check how often the 95% intervals contain the true value. Fixed now:

- **Per request:** the real stratum sizes (rows) and judged counts, from the
  qrels. Each pooled stratum's (100, 1,000, 10,000) relevance rate is its
  observed judged rate. The bulk's rate takes three values: the observed rate
  r_b/n_b, half the rule-(ii) bound p_U/2, and p_U.
- **Each simulated lake:** every document gets a true label at its stratum's
  rate; the judged sample is drawn without replacement, the real judged count
  per stratum; weights are rows/judged as in the estimator. No seed exclusion.
- **Two ranking shapes,** both scoring every document as
  score = 2.0 × relevant + bonus(stratum) + Normal(0, 1):
  - *2010-shaped:* bonus 3.0, 2.0, 1.0, 0.0 for strata 100, 1,000, 10,000 and
    1,000,000 (it favours what the 2010 pools favoured);
  - *unpooled:* bonus 0 everywhere (it finds bulk relevant documents at the
    same rate as pooled ones).
- **Truth:** each shape's true recall@20k over the whole simulated lake, and
  the true difference 2010-shaped − unpooled.
- **Reported:** the share of simulations in which (a) each shape's
  single-contender interval (`bootstrap_recall`, 2,000 reps) contains its true
  recall, and (b) the paired-difference interval contains the true difference.
  500 simulations per request and bulk rate, seed 20261202.
- Nothing is tuned to these rates. They are reported as they come out.
- *Clarification, 2026-12-02 ~01:25Z, before the simulation ran (from the
  code review):* the two shapes draw independent Normal(0, 1) noise, as two
  separate systems would. The bulk rates use every judged document in the
  stratum, seed documents included (the simulated lake has no seed set), so
  they can differ slightly from the scored-set n_b, r_b of rule (ii).

### The rule (b) story, as it happened

Step 4 fixed three pass rules for the scorer before any run (tests/test_pass_rules.py).
Rule (b) said that 20,000/685,592 (about 0.029) must lie inside a random
ranking's 95% bootstrap interval on every request. It failed on 201 and 202
with seed 0: that one random ranking scored 0.8%, with an interval excluding
2.9%.

The rule was wrong, not the scorer. One random ranking's interval carries the
sampling noise of the judged documents, not the randomness of the ranking, and
a random ranking's recall here is right-skewed (about 1 in 5 lands that low).
The check the rule was meant to make, that the estimator is unbiased for a
random ranking, became `test_b2`: averaged over 1,000 random rankings, recall
is within 0.005 of k divided by the estimated scored population. It passes.
`test_b2` was written after rule (b) failed, and is labelled post-hoc in the
code. Rule (b) is kept as written and reported as failed.

## Change B (2026-12-02, approved by Jody): chunking

Jody's decision at checkpoint 1 (Q1: chunk). Fixed before any chunked run:

- **Windows.** Under the `cross-encoder/ms-marco-MiniLM-L-6-v2` tokenizer, a
  window is 512 tokens including the request text and the three special
  tokens, so each holds L = 512 − (request tokens) − 3 document tokens
  (206: 387, 201: 474, 202: 465). Windows overlap by 25%: the stride is
  L − ⌊L/4⌋. At most 16 windows per document, in training and scoring alike;
  text past the 16th window is not read. Documents are first cut to 100,000
  characters (as BM25 and linear are). An empty document has one empty window.
  The share of documents over the cap is reported per request, for the scored
  and seed sets.
- **Dense, chunked (post-hoc).** The same windows, taken as character spans
  of the document, are embedded with bge-small (no request text inside the
  window; it is a bi-encoder). A document's score is its best window's cosine
  similarity. **This rerun is a change made after seeing the first H4 result**
  (dense, truncated, lost to BM25 on all three requests). The truncated row is
  kept and reported beside it.

## Change C: the PyTorch fine-tune (plan step 7), fixed before it runs

As TRAINING_LOOP.md (approved by Jody 12/1, chunking section 12/2):

- `cross-encoder/ms-marco-MiniLM-L-6-v2`, one model per request, trained on
  that request's 0/1 seed documents only.
- A hand-written PyTorch loop. AdamW, lr 2e-5, weight decay 0.01, batch 16
  documents. The learning rate rises linearly from 0 over the first 10% of the
  run's steps (rounded up) and then stays at 2e-5; no decay and no gradient
  clipping are specified, so none is used.
- **Multiple-instance max-pooling.** Every window of a document goes through
  the model; the highest-logit window's output is compared with the document's
  label (BCE with logits, pos_weight = negatives/positives counted per
  document on that run's training documents); the gradient flows through that
  window only. Implementation: the windows are scored without gradient in eval
  mode to find the best one, then that window is run again in train mode
  (dropout on) and the loss taken on it. The gradient of a max goes only
  through its argmax, so this is max-pooling without holding every window's
  activations.
- **Pass count 1 to 4,** by repeated stratified 5-fold cross-validation on the
  seed set only (5 repeats, reshuffled; `RepeatedStratifiedKFold`,
  random_state 0; split by document, stratified by label). Each pass count is
  a separate training run (the warmup depends on the run's length). The
  measure is AUC of the held-out documents' max-window logits. The best pass
  count by mean AUC over the 25 folds is p*; the chosen count is the fewest
  passes whose mean AUC is within one standard error (std over the 25 folds
  / √25) of p*'s.
- **Five training seeds** (0 to 4) on the full seed set with the chosen pass
  count. The seed sets torch's generator (shuffle order, dropout). Reported:
  each seed's recall@20k with its bootstrap interval, the mean, the spread
  across seeds (min, max, std; kept separate from the bootstrap), and each
  seed's paired difference against linear and BM25.
- **First-window variant, one row:** trained and scored on each document's
  first window only, seed 0, the same chosen pass count.
- Scoring: a document's score is its max window logit (eval mode).
- **Compute:** the time per window (forward + backward) is measured on lid's
  CPU first. If the estimated total is ≤ 3 hours, it runs on lid; otherwise as
  a Vertex AI custom training job on one GPU, same code. GPU arithmetic is not
  bit-reproducible, and the record says where it ran.

## Change D (2026-12-02, Jody's calls): Claude, rubric v1 and its tuning

Fixed before any tuning call. The step-9 pilot (50 tune-split seed documents,
each judged twice, draft rubric v0) ran before this and is reported as a pilot.

- **Route:** Sonnet 5.5 (`claude-sonnet-5-5`) through `claude -p` on the
  subscription, effort low, tools off, `--system-prompt` replacing Claude
  Code's prompt. A reply reporting another model is an error.
- **Rubric v1 = round 0** (`claude_judge.rubric_for_round(0)`): Complaint J's
  wording (Volteron Corporation; paragraph 8's "defendant"; one line saying
  that in this collection the Company is Enron), paragraph 10 for 201, and one
  output, a likelihood 0-100 that the document is responsive, with a one-line
  reason. Ranking runs on the likelihood; yes/no for agreement is
  likelihood >= 50.
- **Tuning (judge-kit procedure), on the tune split only.** The held-out split
  (40% of each request's 0/1 seed documents, seed 1, stratified by label) was
  sealed by hash before the pilot.
  - Each round judges the same fixed tuning sample: per request, up to 150
    relevant and 150 not-relevant tune documents (seed 20261203).
  - Up to 3 rounds after round 0. The main lever is the "merely shares words"
    sentence; each round's rubric is in the code and its hash is logged.
    Rounds 1-3 are recorded as judge-kit tuning rounds.
  - **Selection rule:** the final rubric is the round with the highest mean,
    over the three requests, of balanced accuracy, (recall + specificity) / 2,
    on the tuning sample; ties go to the earlier round.
- **The sealed check:** the chosen rubric is frozen in each request's vault,
  every held-out document is judged, and the set is opened once. Reported per
  request: agreement, recall, specificity (Wilson intervals), Cohen's kappa
  (judge-kit's bootstrap interval) and the likelihood ranking's AUC.
- **The test sample** opens only after that, and only on Jody's go. The run
  pauses after about its first 1,000 judged documents for a usage check.

## Change E (2026-12-02, Jody's decision 3): the hybrid's bands

Fixed before any test judgment (`cull hybrid-freeze` writes them, hashed; the
test run refuses to start without them).

- The linear model ranks the collection (score descending, ties by docid
  ascending). *Clarification, 2026-12-03, from the code review, before any test
  judgment or hybrid number:* each request's seed documents are left out of that
  ranking, as they are out of the estimator's population, so the bands sit
  around the same 20,000 cut the estimator uses.
- **Headline band, 5%:** 34,280 documents, centred on the 20,000 cut: linear
  ranks 2,861 to 37,140 inclusive (17,140 on each side of the cut).
- **10% row:** 68,559 documents. It can't be centred without passing rank 1, so
  it is clipped: ranks 1 to 68,559.
- Inside the band, Claude's likelihood orders the documents, ties broken by the
  linear order; outside it, the linear order stands. The hybrid reuses
  Claude-alone's test-sample judgments, so it makes no extra calls; its Claude
  cost is the band's size times Claude's cost per document.

## Readings of H2 and H3 under the paired rule (2026-12-03, before any test-sample result)

- **H2** is read on the paired point differences Claude-alone minus linear: it
  holds if the difference is largest on 206 and smallest on 202.
- **H3**, for each hybrid band: "lands within Claude-alone's range" means
  Claude-alone does not beat the hybrid under the paired rule (Amendment 1 (i))
  on any of the three requests; the cost condition is the band's share of the
  collection (5% band 0.050, 10% band 0.100 of Claude-alone's full-lake calls).
  H3 holds for a band when both hold.
