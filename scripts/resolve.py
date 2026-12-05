"""Step 3 runner: company resolution + ICP filter + staffing agencies.

Usage:
  python -m scripts.resolve
Input:  data/docs/latest.jsonl (Step 1) and data/matches/latest.jsonl (Step 2)
Output: data/resolved/companies.jsonl and data/resolved/matches.jsonl, run log in data/runs/
"""

import os
import sys
from collections import Counter
from pathlib import Path

import yaml
from dotenv import load_dotenv

from app.models import Document, Match
from app.resolve.resolver import resolve
from app.runlog import RunLog
from app.sources.sec_edgar import SecEdgarSource
from app.utils.text import html_to_text


def read_jsonl(path: str, model):
    return [model.model_validate_json(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv()
    cfg = yaml.safe_load(Path("config/icp.yaml").read_text(encoding="utf-8"))
    firmo = yaml.safe_load(Path("config/firmographics.yaml").read_text(encoding="utf-8")) or {}
    docs = read_jsonl("data/docs/latest.jsonl", Document)
    matches = read_jsonl("data/matches/latest.jsonl", Match)

    runlog = RunLog()
    sec = SecEdgarSource({}, runlog)  # reads full filings from the Step 1 cache (no new download)
    headers = {"User-Agent": os.getenv("SEC_USER_AGENT", "")}

    def filing_text(doc):
        try:
            return html_to_text(sec.get_text(doc.url, headers=headers))
        except Exception as e:
            runlog.error("sec_edgar", f"could not read filing {doc.url}: {e}")
            return ""

    print(f"Resolving {len(docs)} documents and {len(matches)} matches ...")
    companies, rmatches = resolve(docs, matches, cfg, firmo, runlog, filing_text)

    out = Path("data/resolved")
    out.mkdir(parents=True, exist_ok=True)
    (out / "companies.jsonl").write_text("\n".join(c.model_dump_json() for c in companies), encoding="utf-8")
    (out / "matches.jsonl").write_text("\n".join(m.model_dump_json() for m in rmatches), encoding="utf-8")
    runlog.save()

    print()
    print(runlog.summary())
    print()
    icp = [c for c in companies if c.in_icp]
    print(f"Companies: {len(companies)}   in ICP: {len(icp)}")
    out_reasons = Counter(r.split(",")[0] for c in companies if not c.in_icp for r in c.icp_reasons if r.startswith("OUT"))
    print("Why companies were left out:", dict(out_reasons))
    print("ICP companies with a known size:", sum(c.employees is not None for c in icp))
    print("ICP companies with a domain:", sum(bool(c.domain) for c in icp))
    print("Merged name variants (examples):")
    for c in [c for c in companies if len(c.aliases) > 1][:8]:
        print(f"   {c.aliases}  ->  {c.name}")

    strong = Counter()
    for m in rmatches:
        if m.strength in ("Very high", "High"):
            strong[m.company_id] += 1
    icp_ids = {c.company_id: c for c in icp}
    strong_icp = [cid for cid in strong if cid in icp_ids]
    print()
    print(f"ICP companies with a Very high/High signal: {len(strong_icp)}   (task needs 25+)")
    for cid in sorted(strong_icp, key=lambda x: -strong[x])[:15]:
        c = icp_ids[cid]
        print(f"   {c.name[:40]:<40} {c.domain or '-':<25} {strong[cid]:>3} strong matches")


if __name__ == "__main__":
    main()
