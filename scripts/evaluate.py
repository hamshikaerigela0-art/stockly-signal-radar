"""Step 7b: compare the tool with your hand labels. Precision and recall, direct and indirect separately.

Usage:
  python -m scripts.evaluate
Input:  eval/labels.csv (your labels) and data/matches/latest.jsonl (the tool's matches)
Output: eval/report.md (metrics + every disagreement, to pick the 3 failure cases)

A match counts as (document, signal). "Pattern" matches (e.g. several planner roles open)
come from many documents, not one, so they are left out of this per-document test.
"""

import csv
import json
import sys
from pathlib import Path

import yaml


def ids(cell: str) -> set[str]:
    return {x.strip() for x in (cell or "").replace(",", ";").split(";") if x.strip()}


def pr(pred: set, gold: set) -> tuple[int, int, int, str, str]:
    tp, fp, fn = len(pred & gold), len(pred - gold), len(gold - pred)
    p = f"{tp / (tp + fp):.2f}" if tp + fp else "n/a"
    r = f"{tp / (tp + fn):.2f}" if tp + fn else "n/a"
    return tp, fp, fn, p, r


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    valid = {s["id"] for s in yaml.safe_load(Path("config/signals.yaml").read_text(encoding="utf-8"))["signals"]}
    rows = list(csv.DictReader(open("eval/labels.csv", encoding="utf-8-sig")))
    docs = {r["doc_id"]: r for r in rows}

    gold = {"direct": set(), "indirect": set()}
    problems = []
    for r in rows:
        for t, col in (("direct", "direct_signals"), ("indirect", "indirect_signals")):
            for s in ids(r[col]):
                if s not in valid:
                    problems.append(f"row {r['n']}: unknown signal id '{s}'")
                gold[t].add((r["doc_id"], s))
    if problems:
        print("Fix these labels first:\n  " + "\n  ".join(problems))
        return

    matches = [json.loads(l) for l in Path("data/matches/latest.jsonl").read_text(encoding="utf-8").splitlines()
               if l.strip()]
    matches = [m for m in matches if m["doc_id"] in docs and m["detector"] != "pattern"]
    pred = {"direct": set(), "indirect": set()}
    detail = {}
    for m in matches:
        k = (m["doc_id"], m["signal_id"])
        pred[m["match_type"]].add(k)
        detail[k] = m

    negatives = [r for r in rows if not ids(r["direct_signals"]) and not ids(r["indirect_signals"])]
    neg_fp = {k for k in pred["direct"] | pred["indirect"] if not (ids(docs[k[0]]["direct_signals"]) | ids(docs[k[0]]["indirect_signals"]))}

    lines = ["# Evaluation report", "",
             f"Labeled documents: **{len(rows)}**  (negatives with no signal: **{len(negatives)}**)", "",
             "| Match type | Tool found | Correct (TP) | Wrong (FP) | Missed (FN) | Precision | Recall |",
             "|---|---|---|---|---|---|---|"]
    for t in ("direct", "indirect"):
        tp, fp, fn, p, r = pr(pred[t], gold[t])
        lines.append(f"| {t.capitalize()} | {len(pred[t])} | {tp} | {fp} | {fn} | {p} | {r} |")
    any_p = {k for t in pred for k in pred[t]}
    any_g = {k for t in gold for k in gold[t]}
    tp, fp, fn, p, r = pr(any_p, any_g)
    lines.append(f"| Any (type ignored) | {len(any_p)} | {tp} | {fp} | {fn} | {p} | {r} |")
    lines += ["", f"False positives on negative documents: **{len(neg_fp)}**", "",
              "Pattern signals (difficulty hiring planners) are excluded: they come from many postings, not one.", "",
              "## Disagreements (use these to pick the 3 failure cases)", ""]

    for k in sorted(any_p - any_g):
        m = detail[k]
        lines.append(f"- **False positive**: #{docs[k[0]]['n']} {docs[k[0]]['company']}: tool said "
                     f"`{k[1]}` ({m['match_type']}, {m['detector']}, conf {m['confidence']}): \"{m['evidence_quote']}\": {m['reason']}")
    for k in sorted(any_g - any_p):
        typ = "direct" if k in gold["direct"] else "indirect"
        lines.append(f"- **Missed**: #{docs[k[0]]['n']} {docs[k[0]]['company']}: you labeled `{k[1]}` ({typ}), tool found nothing")
    for t, other in (("direct", "indirect"), ("indirect", "direct")):
        for k in sorted(pred[t] & gold[other]):
            lines.append(f"- **Wrong type**: #{docs[k[0]]['n']} {docs[k[0]]['company']}: `{k[1]}` tool said {t}, you said {other}")

    report = "\n".join(lines)
    Path("eval/report.md").write_text(report, encoding="utf-8")
    print(report)
    print("\nSaved eval/report.md")


if __name__ == "__main__":
    main()
