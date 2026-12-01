# Design: what exists now

Status 2026-12-01: plan steps 0, 0b and 3 to 6 are done (repo, tracking, data,
scorer, BM25, dense, linear). Not yet built: the PyTorch fine-tune, Claude via
judge-kit, the hybrid and the write-up.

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
  from the full judged sample before seed documents are dropped. That keeps it
  an unbiased domain estimate over the non-seed documents.
- `R_hat = sum(w * rel)`.
- Documents are ordered by score descending, with ties broken by docid
  ascending (the same rule as the full run file).
- A document's estimated rank is the running sum of w, and
  `recall@k = sum(w * rel, est_rank <= k) / R_hat`.
- The interval is a seeded stratified bootstrap: 2,000 replicates, each
  resampling within each stratum, and the 2.5th and 97.5th percentiles.

The interval covers the sampling of the judged documents. It does not cover
assessor error, or the randomness in a contender's own training.

### NIST's estimator, for comparison (`cull.nist`)

`dolegal10eval` needs the full ranking. For each stratum, it multiplies the
judged relevant fraction among that stratum's documents in the top i by the
true count of that stratum's documents in the top i. Ours has to estimate that
count from the sample. The cross-check sends the same BM25 scores through both.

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
- **Linear.** TF-IDF (fitted on the training documents only, sublinear tf,
  English stop words), then logistic regression (C=1, `class_weight=balanced`,
  liblinear; each document truncated to 100k characters). It trains on the
  topic's 0/1 seed documents only; `fit` refuses any other id.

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

It never logs text or document ids.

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
- `test_track.py`: what an MLflow run records.

CI (`.github/workflows/ci.yml`) runs everything except the `data` tests.

## Known limits

- One BM25 configuration and one query formulation per request, both untuned.
- The dense model reads only each document's first 512 tokens.
- The intervals are wide (about ±0.15 to 0.25 recall), because the rest of the
  collection outside the pools is sampled at roughly 1 in 1,100. One relevant
  document there carries about 1,100 documents' weight. On 202, one such
  document is 22% of R_hat.
- Seed labels -1 and -2 are undocumented and are excluded both from training
  and from scoring.
