"""Step 2 runner: find signals in the fetched documents.

Usage:
  python -m scripts.detect             # keyword + LLM + pattern
  python -m scripts.detect --no-llm    # keyword + pattern only (free, no API key needed)
Input:  data/docs/latest.jsonl  (from scripts.fetch)
Output: data/matches/<run_id>.jsonl and data/matches/latest.jsonl, run log in data/runs/
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import yaml
from dotenv import load_dotenv

from app.detect.pipeline import run_detection
from app.detect.signals import load_signals
from app.models import Document
from app.runlog import RunLog


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="data/docs/latest.jsonl")
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()

    load_dotenv()
    signals = load_signals("config/signals.yaml")
    cfg = yaml.safe_load(Path("config/detection.yaml").read_text(encoding="utf-8"))
    docs = [Document.model_validate_json(l) for l in
            Path(args.docs).read_text(encoding="utf-8").splitlines() if l.strip()]

    runlog = RunLog()
    runlog.count("documents_in", len(docs))
    print(f"Detecting signals in {len(docs)} documents ...")
    matches = run_detection(docs, signals, cfg, runlog, use_llm=not args.no_llm)

    out = Path("data/matches")
    out.mkdir(parents=True, exist_ok=True)
    lines = "\n".join(m.model_dump_json() for m in matches)
    (out / f"{runlog.run_id}.jsonl").write_text(lines, encoding="utf-8")
    (out / "latest.jsonl").write_text(lines, encoding="utf-8")
    runlog.save()

    print()
    print(runlog.summary())
    print("LLM:", runlog.llm)
    print()
    print("Matches by type:    ", dict(Counter(m.match_type for m in matches)))
    print("Matches by detector:", dict(Counter(m.detector for m in matches)))
    print("Matches by strength:", dict(Counter(m.strength for m in matches)))
    print("Companies with a Very high/High signal:",
          len({m.company_name.lower() for m in matches if m.strength in ("Very high", "High")}))
    print()
    print("Matches per signal:")
    for sig_id, n in Counter(m.signal_id for m in matches).most_common():
        print(f"  {n:>4}  {sig_id}")
    print()
    print("Examples:")
    for m in matches[:5]:
        print(json.dumps({"company": m.company_name, "signal_id": m.signal_id, "match_type": m.match_type,
                          "evidence_quote": m.evidence_quote, "confidence": m.confidence,
                          "reason": m.reason, "source_url": m.source_url}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
