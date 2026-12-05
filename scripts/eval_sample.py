"""Step 7a: pick documents for hand-labeling (the evaluation set).

Usage:
  python -m scripts.eval_sample
Output:
  eval/labels.csv        <- you fill this in (Excel works)
  eval/documents.txt     <- the full text of each document, to read while labeling

The sheet does NOT show what the tool found, so your labels are not biased by it.
The sample mixes likely positives, possible indirect cases, SEC filings and negatives
(no signal, or not manufacturing). Fixed random seed = the same sample every time.
"""

import csv
import json
import random
import sys
from pathlib import Path

import yaml

from app.detect.llm import is_candidate
from app.detect.text_units import sentences
from app.models import Document

SEED = 42
PLAN = {                      # how many documents of each kind
    "keyword_hit": 14,        # contains a signal keyword (likely direct)
    "llm_candidate": 14,      # planning words but no keyword (possible indirect)
    "sec_filing": 6,          # non-job source
    "negative": 12,           # no trigger words, or clearly not a manufacturer
}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    docs = [Document.model_validate_json(l) for l in
            Path("data/docs/latest.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    keyword_docs = {json.loads(l)["doc_id"] for l in
                    Path("data/matches/latest.jsonl").read_text(encoding="utf-8").splitlines()
                    if l.strip() and json.loads(l)["detector"] == "keyword"}
    terms = yaml.safe_load(Path("config/detection.yaml").read_text(encoding="utf-8"))["llm"]["trigger_terms"]

    jobs = [d for d in docs if d.source_type == "job_posting" and len(d.text) > 150]
    pools = {
        "keyword_hit": [d for d in jobs if d.doc_id in keyword_docs],
        "llm_candidate": [d for d in jobs if d.doc_id not in keyword_docs and is_candidate(d, terms)],
        "sec_filing": [d for d in docs if d.source_type == "sec_filing"],
        "negative": [d for d in jobs if d.doc_id not in keyword_docs and not is_candidate(d, terms)],
    }
    rng = random.Random(SEED)
    picked, seen_companies = [], set()
    for kind, n in PLAN.items():
        pool = pools[kind][:]
        rng.shuffle(pool)
        if len(pool) < n and kind == "negative":   # top up negatives with other job posts
            extra = [d for d in jobs if d not in picked and d not in pool]
            rng.shuffle(extra)
            pool += extra
        got = 0
        for d in pool:
            if got >= n:
                break
            if d.company_name.lower() in seen_companies and kind != "sec_filing":
                continue                     # spread the sample over many companies
            picked.append((kind, d))
            seen_companies.add(d.company_name.lower())
            got += 1
        print(f"{kind:<14} picked {got} of {len(pools[kind])} available")

    out = Path("eval")
    out.mkdir(exist_ok=True)
    rng.shuffle(picked)                      # mix kinds so you label blind
    with open(out / "labels.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["n", "doc_id", "company", "title", "source", "url",
                    "is_manufacturer (y/n)", "direct_signals", "indirect_signals", "notes"])
        for i, (_, d) in enumerate(picked, 1):
            w.writerow([i, d.doc_id, d.company_name, d.title, d.source_type, d.url, "", "", "", ""])

    with open(out / "documents.txt", "w", encoding="utf-8") as f:
        f.write("SIGNAL IDS (copy these exact ids into labels.csv, separated by ;)\n")
        sig = yaml.safe_load(Path("config/signals.yaml").read_text(encoding="utf-8"))["signals"]
        for s in sig:
            f.write(f"  {s['id']:<40} {s['name']}\n")
        f.write("\nDIRECT = the text names the signal itself.  INDIRECT = the work described implies it.\n")
        f.write("Label only what the text shows. Leave both empty if there is no signal.\n")
        for i, (_, d) in enumerate(picked, 1):
            f.write("\n" + "=" * 100 + "\n")
            f.write(f"#{i}  {d.company_name}  |  {d.title}  |  {d.source_type}\n{d.url}\n" + "-" * 100 + "\n")
            for j, s in enumerate(sentences(d.text), 1):
                f.write(f"{j:>3}. {s}\n")
    print(f"\nWrote eval/labels.csv ({len(picked)} documents) and eval/documents.txt")


if __name__ == "__main__":
    main()
