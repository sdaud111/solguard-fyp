"""Implements the NumPy classifiers, calibration and checkpoint serialization."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .gnn import build_pyg_models as build_pyg_models


def _sigmoid(z: np.ndarray) -> np.ndarray:
    z = np.clip(z, -35.0, 35.0)
    return 1.0 / (1.0 + np.exp(-z))


def _binary_metrics(
    y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5
) -> dict[str, float]:
    y_pred = (y_prob >= threshold).astype(np.int64)
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fp_pruned = tn / (fp + tn) if (fp + tn) else 0.0
    return {
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fp_pruned_rate": round(fp_pruned, 4),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
    }


def calibrate_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    *,
    min_recall: float = 0.85,
) -> float:
    best_t = 0.5
    best_score = -1.0
    fallback_t = 0.5
    fallback_f1 = -1.0

    for t in np.linspace(0.15, 0.85, 71):
        m = _binary_metrics(y_true, y_prob, float(t))
        if m["f1"] > fallback_f1:
            fallback_f1 = m["f1"]
            fallback_t = float(t)
        if m["recall"] >= min_recall and m["f1"] > best_score:
            best_score = m["f1"]
            best_t = float(t)

    return round(best_t if best_score >= 0 else fallback_t, 4)


class LinearBaselineDetector:
    model_type = "linear_logistic"

    def __init__(
        self, input_dim: int, lr: float = 0.03, l2: float = 1e-3, epochs: int = 250, seed: int = 42
    ):
        self.input_dim = input_dim
        self.lr = lr
        self.l2 = l2
        self.epochs = epochs
        self.seed = seed
        self.mean = np.zeros(input_dim, dtype=np.float32)
        self.std = np.ones(input_dim, dtype=np.float32)
        self.w = np.zeros(input_dim, dtype=np.float32)
        self.b = 0.0
        self.threshold = 0.5

    def _norm(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mean) / self.std

    def fit(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: np.ndarray | None = None,
        y_val: np.ndarray | None = None,
        sample_weight: np.ndarray | None = None,
    ) -> None:
        self.mean = X_train.mean(axis=0)
        self.std = np.where(X_train.std(axis=0) < 1e-6, 1.0, X_train.std(axis=0))
        Xn = self._norm(X_train)
        n = len(y_train)
        pos_w = n / max(1.0, 2.0 * np.sum(y_train == 1))
        neg_w = n / max(1.0, 2.0 * np.sum(y_train == 0))
        weights = np.where(y_train == 1, pos_w, neg_w).astype(np.float32)
        if sample_weight is not None:
            weights = weights * sample_weight.astype(np.float32)

        mw = np.zeros_like(self.w)
        vw = np.zeros_like(self.w)
        mb = 0.0
        vb = 0.0
        b1, b2, eps = 0.9, 0.999, 1e-8

        best_loss = float("inf")
        best_state = (self.w.copy(), self.b)

        for ep in range(1, self.epochs + 1):
            p = _sigmoid(Xn @ self.w + self.b)
            err = (p - y_train) * weights / n
            gw = Xn.T @ err + self.l2 * self.w
            gb = float(np.sum(err))

            mw = b1 * mw + (1 - b1) * gw
            vw = b2 * vw + (1 - b2) * (gw * gw)
            mwh = mw / (1 - b1**ep)
            vwh = vw / (1 - b2**ep)
            self.w -= self.lr * mwh / (np.sqrt(vwh) + eps)

            mb = b1 * mb + (1 - b1) * gb
            vb = b2 * vb + (1 - b2) * (gb * gb)
            self.b -= self.lr * (mb / (1 - b1**ep)) / (math.sqrt(vb / (1 - b2**ep)) + eps)

            if X_val is not None and y_val is not None and len(y_val) > 0 and ep % 10 == 0:
                pv = self.predict_proba(X_val)
                val_loss = float(
                    -np.mean(y_val * np.log(pv + 1e-7) + (1 - y_val) * np.log(1 - pv + 1e-7))
                )
                if val_loss < best_loss:
                    best_loss = val_loss
                    best_state = (self.w.copy(), self.b)

        if X_val is not None and y_val is not None and len(y_val) > 0:
            self.w, self.b = best_state
            self.threshold = calibrate_threshold(y_val, self.predict_proba(X_val), min_recall=0.85)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return _sigmoid(self._norm(X) @ self.w + self.b)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_type": self.model_type,
            "input_dim": self.input_dim,
            "threshold": self.threshold,
            "mean": self.mean.tolist(),
            "std": self.std.tolist(),
            "w": self.w.tolist(),
            "b": float(self.b),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LinearBaselineDetector":
        obj = cls(int(d["input_dim"]))
        obj.threshold = float(d["threshold"])
        obj.mean = np.asarray(d["mean"], dtype=np.float32)
        obj.std = np.asarray(d["std"], dtype=np.float32)
        obj.w = np.asarray(d["w"], dtype=np.float32)
        obj.b = float(d["b"])
        return obj


class CPGResidualMLPDetector:
    model_type = "cpg_residual_mlp"

    def __init__(
        self,
        input_dim: int,
        hidden1: int = 96,
        hidden2: int = 48,
        lr: float = 0.004,
        weight_decay: float = 3e-3,
        dropout: float = 0.25,
        epochs: int = 100,
        batch_size: int = 256,
        seed: int = 42,
    ):
        self.input_dim = input_dim
        self.hidden1 = hidden1
        self.hidden2 = hidden2
        self.lr = lr
        self.weight_decay = weight_decay
        self.dropout = dropout
        self.epochs = epochs
        self.batch_size = batch_size
        self.seed = seed
        self.threshold = 0.5

        rng = np.random.default_rng(seed)
        self.mean = np.zeros(input_dim, dtype=np.float32)
        self.std = np.ones(input_dim, dtype=np.float32)
        self.W1 = (rng.normal(0, math.sqrt(2.0 / max(1, input_dim)), (input_dim, hidden1))).astype(
            np.float32
        )
        self.b1 = np.zeros(hidden1, dtype=np.float32)
        self.W2 = (rng.normal(0, math.sqrt(2.0 / hidden1), (hidden1, hidden2))).astype(np.float32)
        self.b2 = np.zeros(hidden2, dtype=np.float32)
        self.W3 = (rng.normal(0, math.sqrt(1.0 / hidden2), hidden2)).astype(np.float32)
        self.b3 = 0.0

    def _norm(self, X: np.ndarray) -> np.ndarray:
        return np.clip((X - self.mean) / self.std, -10.0, 10.0)

    def _params(self) -> list[np.ndarray]:
        return [self.W1, self.b1, self.W2, self.b2, self.W3]

    def fit(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: np.ndarray | None = None,
        y_val: np.ndarray | None = None,
        sample_weight: np.ndarray | None = None,
    ) -> None:
        self.mean = X_train.mean(axis=0)
        self.std = np.where(X_train.std(axis=0) < 1e-6, 1.0, X_train.std(axis=0))
        Xn = self._norm(X_train)
        n = len(y_train)
        pos_w = n / max(1.0, 2.0 * float(np.sum(y_train == 1)))
        neg_w = n / max(1.0, 2.0 * float(np.sum(y_train == 0)))
        base_w = np.where(y_train == 1, pos_w, neg_w).astype(np.float32)
        if sample_weight is not None:
            base_w = base_w * sample_weight.astype(np.float32)

        rng = np.random.default_rng(self.seed)
        params = self._params()
        m_states = [np.zeros_like(p) for p in params]
        v_states = [np.zeros_like(p) for p in params]
        mb3 = 0.0
        vb3 = 0.0
        step = 0
        b1, b2, eps = 0.9, 0.999, 1e-8

        best_val_f1 = -1.0
        best_snapshot = None

        for ep in range(1, self.epochs + 1):
            perm = rng.permutation(n)
            lr_now = self.lr * 0.5 * (1.0 + math.cos(math.pi * ep / self.epochs))
            for start in range(0, n, self.batch_size):
                idx = perm[start : start + self.batch_size]
                Xb = Xn[idx]
                yb = y_train[idx]
                wb = base_w[idx]
                bs = float(len(idx))

                z1 = Xb @ self.W1 + self.b1
                h1 = np.where(z1 > 0, z1, 0.1 * z1)
                if self.dropout > 0:
                    m1 = (rng.random(h1.shape) >= self.dropout).astype(np.float32) / (
                        1.0 - self.dropout
                    )
                    h1 = h1 * m1
                z2 = h1 @ self.W2 + self.b2
                h2 = np.where(z2 > 0, z2, 0.1 * z2)
                if self.dropout > 0:
                    m2 = (rng.random(h2.shape) >= self.dropout).astype(np.float32) / (
                        1.0 - self.dropout
                    )
                    h2 = h2 * m2
                logits = h2 @ self.W3 + self.b3
                probs = _sigmoid(logits)

                dlogits = ((probs - yb) * wb) / bs
                gW3 = h2.T @ dlogits + self.weight_decay * self.W3
                gb3 = float(np.sum(dlogits))

                dh2 = np.outer(dlogits, self.W3)
                if self.dropout > 0:
                    dh2 = dh2 * m2
                dz2 = dh2 * np.where(z2 > 0, 1.0, 0.1)
                gW2 = h1.T @ dz2 + self.weight_decay * self.W2
                gb2 = dz2.sum(axis=0)

                dh1 = dz2 @ self.W2.T
                if self.dropout > 0:
                    dh1 = dh1 * m1
                dz1 = dh1 * np.where(z1 > 0, 1.0, 0.1)
                gW1 = Xb.T @ dz1 + self.weight_decay * self.W1
                gb1 = dz1.sum(axis=0)

                step += 1
                grads = [gW1, gb1, gW2, gb2, gW3]
                for p, g, ms, vs in zip(params, grads, m_states, v_states):
                    ms *= b1
                    ms += (1 - b1) * g
                    vs *= b2
                    vs += (1 - b2) * (g * g)
                    mh = ms / (1 - b1**step)
                    vh = vs / (1 - b2**step)
                    p -= lr_now * mh / (np.sqrt(vh) + eps)

                mb3 = b1 * mb3 + (1 - b1) * gb3
                vb3 = b2 * vb3 + (1 - b2) * (gb3 * gb3)
                self.b3 -= lr_now * (mb3 / (1 - b1**step)) / (math.sqrt(vb3 / (1 - b2**step)) + eps)

            if (
                X_val is not None
                and y_val is not None
                and len(y_val) > 0
                and (ep % 5 == 0 or ep == self.epochs)
            ):
                pv = self.predict_proba(X_val)
                t_val = calibrate_threshold(y_val, pv, min_recall=0.85)
                m = _binary_metrics(y_val, pv, t_val)
                score = m["f1"] + 0.15 * m["recall"]
                if score > best_val_f1:
                    best_val_f1 = score
                    best_snapshot = (
                        self.W1.copy(),
                        self.b1.copy(),
                        self.W2.copy(),
                        self.b2.copy(),
                        self.W3.copy(),
                        float(self.b3),
                        t_val,
                    )

        if best_snapshot is not None:
            self.W1, self.b1, self.W2, self.b2, self.W3, self.b3, self.threshold = best_snapshot

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        Xn = self._norm(X)
        z1 = Xn @ self.W1 + self.b1
        h1 = np.where(z1 > 0, z1, 0.1 * z1)
        z2 = h1 @ self.W2 + self.b2
        h2 = np.where(z2 > 0, z2, 0.1 * z2)
        return _sigmoid(h2 @ self.W3 + self.b3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_type": self.model_type,
            "input_dim": self.input_dim,
            "hidden1": self.hidden1,
            "hidden2": self.hidden2,
            "threshold": float(self.threshold),
            "mean": self.mean.tolist(),
            "std": self.std.tolist(),
            "W1": self.W1.tolist(),
            "b1": self.b1.tolist(),
            "W2": self.W2.tolist(),
            "b2": self.b2.tolist(),
            "W3": self.W3.tolist(),
            "b3": float(self.b3),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CPGResidualMLPDetector":
        obj = cls(int(d["input_dim"]), int(d["hidden1"]), int(d["hidden2"]))
        obj.threshold = float(d["threshold"])
        obj.mean = np.asarray(d["mean"], dtype=np.float32)
        obj.std = np.asarray(d["std"], dtype=np.float32)
        obj.W1 = np.asarray(d["W1"], dtype=np.float32)
        obj.b1 = np.asarray(d["b1"], dtype=np.float32)
        obj.W2 = np.asarray(d["W2"], dtype=np.float32)
        obj.b2 = np.asarray(d["b2"], dtype=np.float32)
        obj.W3 = np.asarray(d["W3"], dtype=np.float32)
        obj.b3 = float(d["b3"])
        return obj


def load_cpu_model(path: Path) -> LinearBaselineDetector | CPGResidualMLPDetector:
    payload = json.loads(path.read_text(encoding="utf-8"))
    model_data = payload.get("model", payload)
    mtype = model_data.get("model_type")
    if mtype == LinearBaselineDetector.model_type:
        return LinearBaselineDetector.from_dict(model_data)
    if mtype == CPGResidualMLPDetector.model_type:
        return CPGResidualMLPDetector.from_dict(model_data)
    raise ValueError(f"Unknown CPU detector model_type: {mtype}")
