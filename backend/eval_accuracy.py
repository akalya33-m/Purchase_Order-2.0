"""Reproducible accuracy benchmark for OCR extraction and godown matching.

Usage (from repo root):
    python -m backend.eval_accuracy ocr [--n 24]
    python -m backend.eval_accuracy match

The OCR benchmark renders synthetic order slips (known ground truth) with
degradations such as blur, noise, skew and low contrast, runs the engine and
scores (item name, quantity) pairs. The match benchmark scores OCR-style
misspellings against an in-memory godown catalog without needing a database.
"""

import random
import re
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CATALOG = [
    "Classmate Notebook A4", "Reynolds Ball Pen Blue", "Reynolds Ball Pen Black", "Apsara Pencil HB",
    "Camlin Geometry Box", "Faber Castell Eraser", "Stapler Pins 24/6", "Kangaro Stapler Medium",
    "Fevicol Glue 50g", "Doms Sketch Pens Set", "Cello Highlighter Yellow", "Chart Paper White",
    "A4 Copier Paper Ream", "Sticky Notes 3x3", "Marker Pen Black", "Scientific Calculator",
    "Steel Scale 30cm", "Pencil Sharpener", "Correction Tape", "Spiral Notebook 200 Pages",
]
OUT_OF_STOCK = {"Marker Pen Black", "Correction Tape"}

FONT_CANDIDATES = ["arial.ttf", "segoepr.ttf", "comic.ttf", "calibri.ttf", "times.ttf"]


# Synthetic slip generation provides repeatable ground-truth inputs for OCR tests.
def _font(size, rng):
    for _ in range(len(FONT_CANDIDATES)):
        name = rng.choice(FONT_CANDIDATES)
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_slip(rng, difficulty):
    n = rng.randint(3, 6)
    items = [(name, rng.randint(1, 25)) for name in rng.sample(CATALOG, n)]
    font = _font(rng.randint(26, 34), rng)
    width, row_h = 720, 56
    img = Image.new("L", (width, row_h * (n + 2)), 255)
    draw = ImageDraw.Draw(img)
    draw.text((20, 10), "PURCHASE SLIP", fill=0, font=font)
    for i, (name, qty) in enumerate(items):
        y = row_h * (i + 1) + 10
        sep = rng.choice([" - ", ": ", " ", " x"])
        if rng.random() < 0.5:
            draw.text((20, y), name, fill=0, font=font)
            draw.text((520, y), f"{qty}", fill=0, font=font)
        else:
            draw.text((20, y), f"{name}{sep}{qty}", fill=0, font=font)
    arr = np.array(img)

    if difficulty >= 1:
        arr = cv2.GaussianBlur(arr, (3, 3), 0)
        arr = cv2.convertScaleAbs(arr, alpha=0.75, beta=40)
        noise = rng.gauss(0, 1)
        arr = np.clip(arr.astype(np.int16) + np.random.default_rng(rng.randint(0, 9999)).normal(0, 9, arr.shape), 0, 255).astype(np.uint8)
    if difficulty >= 2:
        h, w = arr.shape
        angle = rng.uniform(-3, 3)
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        arr = cv2.warpAffine(arr, m, (w, h), borderValue=255)
        arr = cv2.resize(arr, (int(w * 0.32), int(h * 0.32)), interpolation=cv2.INTER_AREA)
        # uneven lighting, as in phone photos of slips
        gradient = np.tile(np.linspace(0.55, 1.0, arr.shape[1]), (arr.shape[0], 1))
        arr = (arr * gradient).astype(np.uint8)
        arr = cv2.GaussianBlur(arr, (3, 3), 0)
    return arr, items


def norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def score_pairs(pred, truth):
    """Return (tp, fp, fn); a pair is correct if the name is >=0.85 similar and the quantity equals."""
    from difflib import SequenceMatcher

    remaining = list(truth)
    tp = 0
    for p in pred:
        for t in remaining:
            if p["quantity"] == t[1] and SequenceMatcher(None, norm(p["item_name"]), norm(t[0])).ratio() >= 0.85:
                remaining.remove(t)
                tp += 1
                break
    return tp, len(pred) - tp, len(remaining)


# Exercise the full OCR engine at multiple image-quality levels and report F1.
def run_ocr(n=24, seed=7):
    from backend.ocr_engine import InvoiceOCREngine

    rng = random.Random(seed)
    engine = InvoiceOCREngine()
    tp = fp = fn = 0
    conf = []
    for i in range(n):
        arr, truth = make_slip(rng, difficulty=i % 3)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            path = handle.name
        cv2.imwrite(path, arr)
        pred = engine.extract_items_from_image(path)
        a, b, c = score_pairs(pred, truth)
        tp, fp, fn = tp + a, fp + b, fn + c
        conf.append(engine.confidence)
        Path(path).unlink(missing_ok=True)
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    print(f"OCR items: TP={tp} FP={fp} FN={fn}")
    print(f"precision={precision:.3f} recall={recall:.3f} F1={f1:.3f} mean_ocr_conf={sum(conf)/len(conf):.3f}")
    return f1


def corrupt(name, rng):
    """OCR-style damage: char swaps, dropped spaces, case, abbreviations, truncation."""
    swaps = {"o": "0", "l": "1", "i": "1", "s": "5", "a": "o", "e": "c", "b": "6", "m": "rn"}
    chars = list(name)
    mode = rng.choice(["swap", "space", "drop", "abbr", "trunc", "plural"])
    if mode == "swap":
        idx = [i for i, c in enumerate(chars) if c.lower() in swaps]
        if idx:
            i = rng.choice(idx)
            chars[i] = swaps[chars[i].lower()]
    elif mode == "space":
        return name.replace(" ", "")
    elif mode == "drop":
        i = rng.randrange(1, len(chars) - 1)
        del chars[i]
    elif mode == "abbr":
        words = name.split()
        return " ".join(words[:2]) if len(words) > 2 else name[: max(4, len(name) - 4)]
    elif mode == "trunc":
        return name[: max(5, int(len(name) * 0.7))]
    elif mode == "plural":
        return name + "s"
    return "".join(chars)


# Measure deterministic catalog matching without a database or remote LLM.
def run_match(n=400, seed=11):
    from backend.matching_service import CandidateItem, HybridMatcher

    rng = random.Random(seed)
    catalog = [
        CandidateItem(id=str(i), item=name, quantity=0 if name in OUT_OF_STOCK else 50, price=10, gst_percentage=18)
        for i, name in enumerate(CATALOG)
    ]
    matcher = HybridMatcher.__new__(HybridMatcher)
    correct = wrong = abstain = 0
    for _ in range(n):
        target = rng.choice(catalog)
        raw = corrupt(target.item, rng)
        decision = matcher.local_match(raw, catalog)
        if decision is None:
            abstain += 1
        elif decision.id == target.id:
            correct += 1
        else:
            wrong += 1
    print(f"local (no-LLM) match: correct={correct/n:.3f} wrong={wrong/n:.3f} deferred_to_LLM={abstain/n:.3f}")


if __name__ == "__main__":
    # Keep both benchmarks runnable from one module with reproducible defaults.
    mode = sys.argv[1] if len(sys.argv) > 1 else "ocr"
    count = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else None
    if mode == "ocr":
        run_ocr(count or 24)
    else:
        run_match(count or 400)
