"""Step 1 runner: fetch documents from all enabled sources.

Usage:
  python -m scripts.fetch                      # all sources, use cache
  python -m scripts.fetch --only adzuna        # one source
  python -m scripts.fetch --refresh            # ignore cache, fetch live
Output:
  data/docs/<run_id>.jsonl   and   data/docs/latest.jsonl
  data/runs/<run_id>.json    (run log)
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import yaml
from dotenv import load_dotenv

from app.runlog import RunLog
from app.sources import build_sources


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows terminal safety
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/sources.yaml")
    ap.add_argument("--only", help="comma separated source names")
    ap.add_argument("--refresh", action="store_true", help="ignore cache")
    args = ap.parse_args()

    load_dotenv()
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    runlog = RunLog()
    only = args.only.split(",") if args.only else None

    docs = []
    for source in build_sources(cfg, runlog, use_cache=not args.refresh, only=only):
        print(f"Fetching {source.name} ...")
        try:
            docs.extend(source.fetch())
        except Exception as e:  # one broken source must not stop the run
            runlog.error(source.name, f"crashed: {type(e).__name__}: {e}")

    out_dir = Path("data/docs")
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = "\n".join(d.model_dump_json() for d in docs)
    (out_dir / f"{runlog.run_id}.jsonl").write_text(lines, encoding="utf-8")
    (out_dir / "latest.jsonl").write_text(lines, encoding="utf-8")
    runlog.count("documents_total", len(docs))
    runlog.save()

    print()
    print(runlog.summary())
    print()
    print("Docs per source:", dict(Counter(d.source for d in docs)))
    print("Unique companies:", len({d.company_name.lower() for d in docs if d.company_name}))
    for d in docs[:3]:
        print("-" * 60)
        print(json.dumps({"company": d.company_name, "title": d.title, "url": d.url,
                          "published_at": d.published_at, "text": d.text[:300]}, indent=2))


if __name__ == "__main__":
    main()