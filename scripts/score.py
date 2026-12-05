"""Step 4 runner: score and rank companies.

Usage:
  python -m scripts.score
Input:  data/resolved/companies.jsonl and data/resolved/matches.jsonl (Step 3)
Output: data/scored/companies.jsonl (ranked, with score breakdown)
"""

import sys
from collections import Counter
from pathlib import Path

import yaml

from app.models import Company, Match
from app.score.scorer import rank


def read_jsonl(path, model):
    return [model.model_validate_json(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = yaml.safe_load(Path("config/scoring.yaml").read_text(encoding="utf-8"))
    companies = read_jsonl("data/resolved/companies.jsonl", Company)
    matches = read_jsonl("data/resolved/matches.jsonl", Match)

    ranked = rank(companies, matches, cfg)
    out = Path("data/scored")
    out.mkdir(parents=True, exist_ok=True)
    (out / "companies.jsonl").write_text("\n".join(s.model_dump_json() for s in ranked), encoding="utf-8")

    tiers = Counter(s.tier for s in ranked)
    print(f"Ranked {len(ranked)} ICP companies:  Hot {tiers['Hot']}   Warm {tiers['Warm']}   Watch {tiers['Watch']}")
    strong = [s for s in ranked if any(x.strength in ('Very high', 'High') for x in s.signals)]
    print(f"Companies with a Very high/High signal: {len(strong)}   (task needs 25+)")
    print()
    print(f"{'#':>3}  {'Company':<34} {'Tier':<6} {'Score':>6}  {'#Sig':>4}  Top signals")
    for s in ranked[:30]:
        top = ", ".join(x.signal_name for x in s.signals[:2])
        print(f"{s.rank:>3}  {s.company.name[:34]:<34} {s.tier:<6} {s.score:>6.2f}  {len(s.signals):>4}  {top[:70]}")
    if ranked:
        print()
        print(f"How #1 ({ranked[0].company.name}) was scored:")
        for line in ranked[0].breakdown:
            print("   " + line)


if __name__ == "__main__":
    main()
