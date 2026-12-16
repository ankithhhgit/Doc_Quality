"""Randomised stress test (not part of the labelled dataset).

    python -m dataset.stress

Generates 48 new images (6 per category) with random layouts, angles, scales
and degradation severities, and checks accept/reject. Its purpose is to find
where the system breaks, not to produce a headline number. It found two real
bugs during development (see app/orientation.py: binarised OSD fallback, and
OCR verification of that fallback).
"""
import io
import os
import tempfile

os.environ.setdefault("PQG_STORAGE_DIR", tempfile.mkdtemp(prefix="pqg-stress-"))
import numpy as np
from PIL import Image
from dataset import synth as S
from app.pipeline import inspect_image
KINDS = ["invoice", "bank_statement", "letter", "form", "minimal", "id_card"]
TEXTY = ["invoice", "bank_statement", "letter", "form"]
def photo(rng, kind=None, **kw):
    kind = kind or KINDS[rng.integers(len(KINDS))]
    canvas = (1600, 1200) if kind == "id_card" else (1200, 1600)
    kw.setdefault("scale", rng.uniform(0.6, 0.85)); kw.setdefault("angle", rng.uniform(-5, 5))
    return S.photograph(S.render_page(kind), rng, canvas=canvas, **kw), kind
def make(cat, rng):
    if cat == "clear": return photo(rng)[0], "ACCEPT", None
    if cat == "blurry":
        img, _ = photo(rng)
        if rng.random() < 0.5: r = rng.uniform(3, 5); return S.gaussian_blur(img, r), "REJECT", f"r={r:.1f}"
        L = int(rng.integers(15, 31)); a = rng.uniform(0, 180); return S.motion_blur(img, L, a), "REJECT", f"L={L} a={a:.0f}"
    if cat == "dark": f = rng.uniform(0.15, 0.35); return S.darken(photo(rng)[0], rng, f), "REJECT", f"x{f:.2f}"
    if cat == "glare":
        img, _ = photo(rng, kind=TEXTY[rng.integers(4)], scale=0.78, angle=0)
        c = (rng.uniform(450, 750), rng.uniform(550, 1000)); rad = rng.uniform(180, 280)
        return S.add_glare(img, c, rad), "REJECT", f"c=({c[0]:.0f},{c[1]:.0f}) r={rad:.0f}"
    if cat == "cropped":
        side = ["left", "right", "top", "bottom"][rng.integers(4)]; amt = rng.uniform(0.3, 0.45)
        off = {"left": (-int(1200*amt), 0), "right": (int(1200*amt), 0), "top": (0, -int(1600*amt)), "bottom": (0, int(1600*amt))}[side]
        return photo(rng, kind=TEXTY[rng.integers(4)], scale=0.95, offset=off)[0], "REJECT", f"{side} {amt:.0%}"
    if cat == "lowres": L = int(rng.integers(300, 451)); return S.low_resolution(photo(rng)[0], L), "REJECT", f"{L}px"
    if cat == "nondoc": return (S.landscape(rng) if rng.random() < 0.5 else S.still_life(rng)), "REJECT", None
    if cat == "rotated":
        img, k = photo(rng, kind=TEXTY[rng.integers(4)]); ang = int([90, 180, 270][rng.integers(3)])
        return img.rotate(ang, expand=True), "ACCEPT", f"{k} {ang}"


def main():
    cats = ["clear", "blurry", "dark", "glare", "cropped", "lowres", "nondoc", "rotated"]
    stats = {c: [0, 0] for c in cats}; fails = []
    for c in cats:
        for i in range(6):
            rng = np.random.default_rng(50_000 + 100 * cats.index(c) + i)
            img, exp, note = make(c, rng)
            buf = io.BytesIO(); img.convert("RGB").save(buf, "JPEG", quality=88)
            r = inspect_image("x" * 32, buf.getvalue())
            got = "REJECT" if r["decision"] == "REJECTED" else "ACCEPT"
            stats[c][1] += 1
            if got == exp: stats[c][0] += 1
            else: fails.append((c, i, note, r["decision"], [x["code"] for x in r["reasons"]],
                                {k: (v["status"], v["score"]) for k, v in r["checks"].items() if v["status"] != "pass"}))
    tot = sum(v[0] for v in stats.values()), sum(v[1] for v in stats.values())
    print("per category:", {c: f"{a}/{b}" for c, (a, b) in stats.items()})
    print(f"TOTAL {tot[0]}/{tot[1]} = {100*tot[0]/tot[1]:.1f}%")
    for f in fails: print("FAIL", f)


if __name__ == "__main__":
    main()
