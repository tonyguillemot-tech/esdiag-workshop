#!/usr/bin/env python3
"""Lint the walkthrough content: python3 lint_content.py  (run from site/). Exit 1 on error."""
import json, os, re, sys
ROOT = os.path.dirname(os.path.abspath(__file__))
ids = {l.split("|")[1].strip() for l in open(os.path.join(ROOT, "dashboards.txt")) if "|" in l}
err = []
def e(m): err.append(m)
langs = {}
for L in ("en", "fr"):
    d = os.path.join(ROOT, "content", L)
    for f in sorted(os.listdir(d)):
        if not re.fullmatch(r"\d\d\.json", f): continue
        try: sc = json.load(open(os.path.join(d, f), encoding="utf-8"))
        except Exception as x: e(f"{L}/{f}: invalid JSON {x}"); continue
        langs.setdefault(f, {})[L] = sc
        for k in ("id", "title", "level", "cluster", "context", "steps"):
            if k not in sc: e(f"{L}/{f}: missing {k}")
        if sc.get("id") != f[:2]: e(f"{L}/{f}: id != filename")
        if sc.get("cluster") != f"atelier-esdiag-{f[:2]}": e(f"{L}/{f}: cluster name")
        steps = sc.get("steps", [])
        if not 4 <= len(steps) <= 7: e(f"{L}/{f}: {len(steps)} steps (want 4-7)")
        seen = set()
        for s in steps:
            for k in ("id", "title", "text", "question", "options", "correct", "hints", "explanation"):
                if k not in s: e(f"{L}/{f}/{s.get('id')}: missing {k}")
            if s.get("id") in seen: e(f"{L}/{f}: duplicate step id {s.get('id')}")
            seen.add(s.get("id"))
            n = len(s.get("options", []))
            if not 3 <= n <= 5: e(f"{L}/{f}/{s.get('id')}: {n} options")
            if not s.get("correct") or any((not isinstance(c, int)) or c < 0 or c >= n for c in s.get("correct", [])):
                e(f"{L}/{f}/{s.get('id')}: bad correct index")
            for o in s.get("open", []):
                if not o.get("discover") and o.get("dashboard") not in ids: e(f"{L}/{f}/{s.get('id')}: unknown dashboard {o.get('dashboard')}")
            if not s.get("hints"): e(f"{L}/{f}/{s.get('id')}: no hints")
for f, d in langs.items():
    if set(d) != {"en", "fr"}: e(f"{f}: missing a language"); continue
    a, b = d["en"]["steps"], d["fr"]["steps"]
    if len(a) != len(b): e(f"{f}: step count differs en/fr"); continue
    for x, y in zip(a, b):
        if x["id"] != y["id"] or x["correct"] != y["correct"] or len(x["options"]) != len(y["options"]) \
           or [o.get("dashboard") for o in x.get("open", [])] != [o.get("dashboard") for o in y.get("open", [])]:
            e(f"{f}/{x['id']}: en/fr structure differs (id, correct, options, dashboards)")
print("\n".join(err) if err else f"content OK ({len(langs)} scenarios)")
sys.exit(1 if err else 0)
