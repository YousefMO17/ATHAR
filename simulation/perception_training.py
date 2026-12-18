"""Train and evaluate ATHAR's simulation classifier (ATH-601, D-45). Simulator side: it uses labels.

Deterministic: fixed seeds for the training and the held-out test set. Every metric is measured on
the held-out set; nothing is estimated. The model is written to the data folder, never to Git.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ai_interfaces.perception import META_FILE, MODEL_FILE, UNKNOWN
from simulation.appearance import CLASSES, FEATURES, dataset

VERSION = "sim-classifier-1"
TRAIN_SEED, TEST_SEED = 601, 6010
TRAIN_N, TEST_N = 6000, 3000
UNKNOWN_THRESHOLD = 0.55


def train(folder: Path) -> dict:
    import joblib
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

    x, y, r = dataset(TRAIN_N, TRAIN_SEED)
    model = RandomForestClassifier(n_estimators=120, min_samples_leaf=2, random_state=TRAIN_SEED, n_jobs=1)
    model.fit(np.column_stack([x, r]), y)

    tx, ty, tr = dataset(TEST_N, TEST_SEED)
    probs = model.predict_proba(np.column_stack([tx, tr]))
    classes = list(model.classes_)
    best = probs.argmax(axis=1)
    raw = np.array([classes[k] for k in best])
    accepted = probs.max(axis=1) >= UNKNOWN_THRESHOLD
    final = np.where(accepted, raw, UNKNOWN)
    p, rc, f1, support = precision_recall_fscore_support(ty, raw, labels=list(CLASSES), average=None, zero_division=0)
    metrics = {
        "test_samples": TEST_N,
        "accuracy_without_unknown": round(float((raw == ty).mean()), 4),
        "macro_f1": round(float(f1.mean()), 4),
        "per_class": {c: {"precision": round(float(p[i]), 4), "recall": round(float(rc[i]), 4),
                          "f1": round(float(f1[i]), 4), "support": int(support[i])} for i, c in enumerate(CLASSES)},
        "confusion_matrix": {"labels": list(CLASSES),
                             "rows_true_cols_predicted": confusion_matrix(ty, raw, labels=list(CLASSES)).tolist()},
        "unknown_threshold": UNKNOWN_THRESHOLD,
        "unknown_rate": round(float((final == UNKNOWN).mean()), 4),
        "accuracy_when_accepted": round(float((raw[accepted] == ty[accepted]).mean()), 4) if accepted.any() else None,
        "person_recall_when_accepted": round(float(((final == "person") & (ty == "person")).sum() / max(1, (ty == "person").sum())), 4),
    }
    meta = {"version": VERSION, "backend": "athar-sim-classifier", "features": list(FEATURES) + ["range_m"],
            "classes": classes, "unknown_threshold": UNKNOWN_THRESHOLD,
            "trained_on": f"{TRAIN_N} synthetic appearance samples (seed {TRAIN_SEED}); simulation only",
            "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "metrics": metrics,
            "note": "Measured on a held-out synthetic set. Not a real-world or image-based accuracy."}
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, folder / MODEL_FILE, compress=3)
    (folder / META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def ensure(folder: Path) -> dict:
    """Train once; later starts reuse the saved model if its version matches."""
    meta_path = folder / META_FILE
    if (folder / MODEL_FILE).exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("version") == VERSION:
            return meta
    return train(folder)


if __name__ == "__main__":
    import sys
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "data/models")
    print(json.dumps(train(out)["metrics"], indent=2))
