"""Contender 3: a cross-encoder fine-tuned with a hand-written PyTorch loop.

PREREGISTRATION.md, change C, fixed before any run:
- start: cross-encoder/ms-marco-MiniLM-L-6-v2, one model per request;
- input: "[CLS] request [SEP] window [SEP]", the windows of cull.chunking
  (512 tokens with the request, 25% overlap, at most 16 per document);
- loss: multiple-instance max-pooling. Every window of a document is scored
  (eval mode, no gradient) to find its best window; that window is run again in
  train mode and BCE-with-logits is taken on it against the document's label,
  with pos_weight = negatives / positives counted per document. The gradient of
  a max flows only through its argmax, so this is max-pooling without keeping
  every window's activations;
- AdamW (lr 2e-5, weight decay 0.01), batch 16 documents, the learning rate
  rising linearly over the first 10% of steps (rounded up), then constant; no
  decay, no gradient clipping;
- pass count 1-4 by repeated stratified 5-fold CV on the seed set (see
  `cv_table` and `choose_passes`), then 5 training seeds on the full seed set;
- score: a document's max window logit.

Training only ever sees seed documents: `check_ids` refuses any other id before
any text is read.
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence

import numpy as np

from cull.contenders.linear import LeakageError

MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
PARAMS = {
    "model": MODEL,
    "lr": 2e-5,
    "weight_decay": 0.01,
    "batch_docs": 16,
    "warmup_frac": 0.1,
    "schedule": "linear warmup then constant",
    "loss": "BCEWithLogits, pos_weight=neg/pos per document, max-pooled over windows",
    "passes_grid": "1,2,3,4",
    "cv": "RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=0)",
    "cv_train_seed": 0,
    "cv_metric": "AUC",
    "cv_rule": "fewest passes within one SE of the best mean AUC",
    "train_seeds": "0,1,2,3,4",
}
PASSES_GRID = (1, 2, 3, 4)
CV_SPLITS = 5
CV_REPEATS = 5
CV_RANDOM_STATE = 0
CV_TRAIN_SEED = 0
TRAIN_SEEDS = (0, 1, 2, 3, 4)


def check_ids(train_ids: Sequence[str], allowed: frozenset[str], scored_ids: Sequence[str] = ()) -> None:
    """Refuse training on anything but seed documents, and scoring any seed document."""
    outside = set(train_ids) - set(allowed)
    if outside:
        raise LeakageError(f"{len(outside)} training ids are not seed documents")
    both = set(scored_ids) & set(allowed)
    if both:
        raise LeakageError(f"{len(both)} scored ids are seed documents")


def load(revision: str | None = None):
    """(local snapshot path, revision sha, tokenizer)."""
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer

    path = snapshot_download(MODEL, revision=revision)
    rev = path.rstrip("/").rsplit("/", 1)[-1]
    return path, rev, AutoTokenizer.from_pretrained(path)


def new_model(path: str, device: str):
    from transformers import AutoModelForSequenceClassification

    m = AutoModelForSequenceClassification.from_pretrained(path, num_labels=1, attn_implementation="sdpa")
    return m.to(device)


# ---------------------------------------------------------------- encoding


class Encoded:
    """One request's documents as window token ids, ready for the model."""

    def __init__(self, tokenizer, request: str, docs_windows):
        self.q = list(tokenizer(request, add_special_tokens=False)["input_ids"])
        self.cls = tokenizer.cls_token_id
        self.sep = tokenizer.sep_token_id
        self.pad = tokenizer.pad_token_id or 0
        self.docs = [[self._pair(w) for w in d.ids] for d in docs_windows]

    def _pair(self, w) -> np.ndarray:
        return np.asarray([self.cls, *self.q, self.sep, *w, self.sep], dtype=np.int64)

    @property
    def qlen(self) -> int:
        return len(self.q)

    def subset(self, idx: Sequence[int], first_only: bool = False) -> list[list[np.ndarray]]:
        return [self.docs[i][:1] if first_only else self.docs[i] for i in idx]


def collate(windows: Sequence[np.ndarray], qlen: int, pad: int, device: str) -> dict:
    import torch

    n = max(len(w) for w in windows)
    ids = torch.full((len(windows), n), pad, dtype=torch.long)
    mask = torch.zeros((len(windows), n), dtype=torch.long)
    types = torch.zeros((len(windows), n), dtype=torch.long)
    for i, w in enumerate(windows):
        ids[i, : len(w)] = torch.from_numpy(w)
        mask[i, : len(w)] = 1
        types[i, qlen + 2 : len(w)] = 1
    return {"input_ids": ids.to(device), "attention_mask": mask.to(device), "token_type_ids": types.to(device)}


def window_logits(model, windows: Sequence[np.ndarray], qlen: int, pad: int, device: str, chunk: int = 64) -> np.ndarray:
    """Logit per window, eval mode, no gradient. Windows are length-sorted for padding."""
    import torch

    model.eval()
    out = np.empty(len(windows), dtype=np.float64)
    order = np.argsort([len(w) for w in windows], kind="stable")
    with torch.no_grad():
        for a in range(0, len(order), chunk):
            sel = order[a : a + chunk]
            x = collate([windows[i] for i in sel], qlen, pad, device)
            out[sel] = model(**x).logits.squeeze(-1).float().cpu().numpy()
    return out


def score(model, docs: Sequence[Sequence[np.ndarray]], qlen: int, pad: int, device: str, chunk: int = 64) -> np.ndarray:
    """A document's score is its max window logit."""
    flat = [w for d in docs for w in d]
    owner = np.repeat(np.arange(len(docs)), [len(d) for d in docs])
    lg = window_logits(model, flat, qlen, pad, device, chunk)
    s = np.full(len(docs), -np.inf)
    np.maximum.at(s, owner, lg)
    return s


# ---------------------------------------------------------------- the loop


def warmup_factor(step: int, warm: int) -> float:
    """Learning-rate multiplier: rises linearly from 0 over `warm` steps, then 1."""
    return min(1.0, step / warm)


def cv_cache_key(topic: int, ids, labels, request: str, length: int, fingerprint: str) -> str:
    """Names a CV cache directory by everything a fold's AUC depends on, so a
    reused work directory never feeds stale folds into the pass-count choice."""
    import hashlib
    import json

    blob = json.dumps({"topic": topic, "ids": list(ids), "labels": [int(x) for x in labels], "request": request, "length": length, "fingerprint": fingerprint, "params": PARAMS}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def train(model, docs: Sequence[Sequence[np.ndarray]], labels: Sequence[int], passes: int, seed: int, qlen: int, pad: int, device: str, chunk: int = 64) -> dict:
    """Fine-tune `model` in place. Returns counts and timings (no text)."""
    import torch

    labels = np.asarray(labels, dtype=np.float32)
    n = len(docs)
    pos = float(labels.sum())
    neg = float(n - pos)
    if pos == 0 or neg == 0:
        raise ValueError("training needs both classes")
    torch.manual_seed(seed)
    if device.startswith("cuda"):
        torch.cuda.manual_seed_all(seed)
    gen = torch.Generator().manual_seed(seed)

    bs = PARAMS["batch_docs"]
    steps_per_pass = math.ceil(n / bs)
    total = passes * steps_per_pass
    warm = math.ceil(PARAMS["warmup_frac"] * total)
    opt = torch.optim.AdamW(model.parameters(), lr=PARAMS["lr"], weight_decay=PARAMS["weight_decay"])
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda step: warmup_factor(step, warm))
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor([neg / pos], device=device))

    t0 = time.time()
    windows_seen = 0
    losses = []
    for _ in range(passes):
        perm = torch.randperm(n, generator=gen).numpy()
        for a in range(0, n, bs):
            batch = perm[a : a + bs]
            # 1. every window of every document, no gradient: find each document's best window
            best = []
            pick: dict[int, int] = {}
            multi = [i for i in batch if len(docs[i]) > 1]
            if multi:
                flat = [w for i in multi for w in docs[i]]
                lg = window_logits(model, flat, qlen, pad, device, chunk)
                start = 0
                for i in multi:
                    k = len(docs[i])
                    pick[i] = int(np.argmax(lg[start : start + k]))
                    start += k
                windows_seen += len(flat)
            for i in batch:
                best.append(docs[i][pick[i]] if len(docs[i]) > 1 else docs[i][0])
            # 2. the best windows again, train mode: forward, loss, backward, step
            model.train()
            x = collate(best, qlen, pad, device)
            y = torch.from_numpy(labels[batch]).to(device)
            logit = model(**x).logits.squeeze(-1)
            loss = loss_fn(logit, y)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
            windows_seen += len(best)
            losses.append(float(loss.detach().cpu()))
    model.eval()
    return {
        "docs": n,
        "positives": int(pos),
        "pos_weight": neg / pos,
        "passes": passes,
        "steps": total,
        "warmup_steps": warm,
        "windows_forwarded": windows_seen,
        "seconds": time.time() - t0,
        "final_pass_mean_loss": float(np.mean(losses[-steps_per_pass:])),
    }


# ---------------------------------------------------------------- pass count


def cv_splits(labels: Sequence[int]) -> list[tuple[np.ndarray, np.ndarray]]:
    from sklearn.model_selection import RepeatedStratifiedKFold

    y = np.asarray(labels)
    r = RepeatedStratifiedKFold(n_splits=CV_SPLITS, n_repeats=CV_REPEATS, random_state=CV_RANDOM_STATE)
    return list(r.split(np.zeros(len(y)), y))


def choose_passes(table: Sequence[dict]) -> dict:
    """Best mean AUC, then the fewest passes within one standard error of it."""
    by = {}
    for row in table:
        by.setdefault(row["passes"], []).append(row["auc"])
    summary = {}
    for p, v in sorted(by.items()):
        a = np.asarray(v, dtype=np.float64)
        summary[p] = {"mean": float(a.mean()), "se": float(a.std(ddof=1) / math.sqrt(len(a))) if len(a) > 1 else 0.0, "folds": len(a)}
    best = max(summary, key=lambda p: (summary[p]["mean"], -p))
    floor = summary[best]["mean"] - summary[best]["se"]
    chosen = min(p for p in summary if summary[p]["mean"] >= floor)
    return {"summary": summary, "best": best, "chosen": chosen}
