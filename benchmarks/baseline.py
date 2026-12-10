"""Compare naam with plain string similarity on the same labelled pairs.

Baselines (difflib, Python standard library):
  ratio        SequenceMatcher on the lowercased full strings
  token_sort   same, after sorting the words (order-insensitive)
Each baseline's threshold is chosen to maximise F1 on the dev pairs, then applied unchanged to the held-out pairs.
"""
import json
import os
import sys
from difflib import SequenceMatcher

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import naam  # noqa: E402

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def ratio(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def token_sort(a, b):
    return ratio(" ".join(sorted(a.lower().split())), " ".join(sorted(b.lower().split())))


def prf(rows, pred):
    tp = sum(1 for r, p in zip(rows, pred) if p and r["same"])
    fp = sum(1 for r, p in zip(rows, pred) if p and not r["same"])
    fn = sum(1 for r, p in zip(rows, pred) if not p and r["same"])
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def best_threshold(rows, fn):
    scores = [fn(r["a"], r["b"]) for r in rows]
    return max((prf(rows, [s >= t for s in scores])[2], t) for t in [x / 100 for x in range(30, 100)])[1]


def main():
    dev, held = load("dev_pairs.jsonl"), load("heldout_pairs.jsonl")
    print(f"{'method':<36}{'dev F1':>8}{'held-out P':>12}{'R':>6}{'F1':>6}")
    for name, fn in (("difflib ratio", ratio), ("difflib token_sort", token_sort)):
        t = best_threshold(dev, fn)
        d = prf(dev, [fn(r["a"], r["b"]) >= t for r in dev])
        h = prf(held, [fn(r["a"], r["b"]) >= t for r in held])
        print(f"{name + f' (threshold {t:.2f})':<36}{d[2]:>8.3f}{h[0]:>12.3f}{h[1]:>6.3f}{h[2]:>6.3f}")
    d = prf(dev, [naam.compare(r["a"], r["b"]).decision != "different" for r in dev])
    h = prf(held, [naam.compare(r["a"], r["b"]).decision != "different" for r in held])
    print(f"{'naam (same or likely)':<36}{d[2]:>8.3f}{h[0]:>12.3f}{h[1]:>6.3f}{h[2]:>6.3f}")


if __name__ == "__main__":
    main()
