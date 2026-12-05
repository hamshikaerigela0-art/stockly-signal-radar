"""Run the WHOLE pipeline (fetch -> detect -> resolve -> score -> export) in one command.

Usage:
  python -m scripts.run                                  # default scan from config (uses cache)
  python -m scripts.run --query "material planner" --region Ohio   # custom search (1 Adzuna call)
  python -m scripts.run --companies "Acme Manufacturing,boltind.com"
  python -m scripts.run --no-llm                         # skip the LLM pass
Output: data/exports/companies.csv, evidence.csv, companies.json
"""

import argparse
import sys

from app import pipeline


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--query")
    ap.add_argument("--region")
    ap.add_argument("--companies", help="comma separated names or domains")
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()
    res = pipeline.scan(args.query, args.region,
                        [c for c in (args.companies or "").split(",") if c.strip()] or None,
                        use_llm=not args.no_llm)
    c = res["run_log"]["counters"]
    print(f"\nRanked {res['companies']} companies: Hot {c.get('tier_hot', 0)}, "
          f"Warm {c.get('tier_warm', 0)}, Watch {c.get('tier_watch', 0)}")
    print("LLM:", res["run_log"]["llm"])
    for e in res["run_log"]["errors"][:10]:
        print("ERROR", e["source"], e["message"])
    print("Exports: data/exports/companies.csv, data/exports/evidence.csv, data/exports/companies.json")


if __name__ == "__main__":
    main()
