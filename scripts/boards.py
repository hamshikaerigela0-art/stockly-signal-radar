"""Helper for Greenhouse / Lever board lists.

  python -m scripts.boards check      # test every board in config/sources.yaml
  python -m scripts.boards discover   # take company names found by Adzuna
                                      # (data/docs/latest.jsonl) and test if they
                                      # have a public Greenhouse or Lever board

Discover only PRINTS candidates. You check each one is the right company,
then paste it into config/sources.yaml.
"""

import json
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import httpx
import yaml

GH = "https://boards-api.greenhouse.io/v1/boards/{t}"
LV = "https://api.lever.co/v0/postings/{t}"
SUFFIXES = r"\b(inc|incorporated|llc|l\.l\.c|corp|corporation|co|company|ltd|limited|lp|plc|group|holdings|the)\b"

client = httpx.Client(timeout=20, headers={"User-Agent": "stockly-signal-radar/0.1"})


def greenhouse(token: str):
    r = client.get(GH.format(t=token) + "/jobs")
    if r.status_code != 200:
        return None
    name = client.get(GH.format(t=token)).json().get("name", token)
    return name, len(r.json().get("jobs", []))


def lever(token: str):
    r = client.get(LV.format(t=token), params={"mode": "json"})
    if r.status_code != 200 or not isinstance(r.json(), list) or not r.json():
        return None
    first = r.json()[0].get("hostedUrl", "")
    return first, len(r.json())


def norm(name: str) -> list[str]:
    base = re.sub(SUFFIXES, " ", (name or "").lower().replace("&", " and "))
    return re.findall(r"[a-z0-9]+", base)


def slugs(company: str) -> list[str]:
    """Only FULL-name guesses. First-word-only guesses matched wrong companies."""
    words = norm(company)
    if not words:
        return []
    return list(dict.fromkeys(["".join(words), "-".join(words)]))


def same_company(a: str, b: str) -> bool:
    """Board name must match the Adzuna company name (after removing Inc, LLC...)."""
    x, y = "".join(norm(a)), "".join(norm(b))
    return bool(x) and (x == y or SequenceMatcher(None, x, y).ratio() >= 0.85)


def check():
    cfg = yaml.safe_load(Path("config/sources.yaml").read_text(encoding="utf-8"))
    for kind, fn in (("greenhouse", greenhouse), ("lever", lever)):
        for b in cfg["sources"][kind].get("boards", []):
            res = fn(b["token"])
            status = f"OK  {res[1]} jobs  ({res[0]})" if res else "NOT FOUND"
            print(f"{kind:<11} {b['token']:<30} {status}")
            time.sleep(0.5)


def discover():
    path = Path("data/docs/latest.jsonl")
    if not path.exists():
        sys.exit("Run `python -m scripts.fetch --only adzuna` first.")
    names = sorted({json.loads(l)["company_name"] for l in path.read_text(encoding="utf-8").splitlines()
                    if l.strip() and json.loads(l)["source"] == "adzuna"} - {""})
    print(f"Testing {len(names)} company names ...\n")
    for name in names:
        for slug in slugs(name):
            for kind, fn in (("greenhouse", greenhouse), ("lever", lever)):
                try:
                    res = fn(slug)
                except httpx.HTTPError:
                    res = None
                time.sleep(0.3)
                if res and res[1] == 0:
                    res = None  # empty board is useless
                if res and kind == "greenhouse" and not same_company(res[0], name):
                    res = None  # board belongs to a different company
                if res:
                    print(f"# {name}  ->  {kind}: {res[0]}  ({res[1]} jobs)  VERIFY")
                    print(f"  - {{token: {slug}, company: \"{name}\", domain: }}")
                    break
            else:
                continue
            break


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows terminal safety
    {"check": check, "discover": discover}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
    