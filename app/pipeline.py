"""The whole pipeline in one place: source -> extract -> resolve -> score -> output.
Used by the API, the UI and the command line, so all three give the same result.

Run modes:
  scan()            on-demand scan: from config, or a custom search query and/or region, or a company list
  lookup_domain()   single-company lookup by domain
"""

import copy
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

from app.detect.pipeline import run_detection
from app.detect.signals import load_signals
from app.models import Company, Document, Match
from app.output.export import COMPANY_COLUMNS, EVIDENCE_COLUMNS, company_row, evidence_row, to_csv, to_json
from app.output.handoff import handoff
from app.resolve.names import NameCleaner
from app.resolve.resolver import resolve
from app.runlog import RunLog
from app.score.scorer import ScoredCompany, rank
from app.sources import build_sources
from app.sources.sec_edgar import SecEdgarSource
from app.utils.text import html_to_text

DATA = Path("data")
EXPORTS = DATA / "exports"


def cfg(name: str) -> dict:
    return yaml.safe_load(Path(f"config/{name}.yaml").read_text(encoding="utf-8")) or {}


def _write_jsonl(path: Path, items) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(i.model_dump_json() for i in items), encoding="utf-8")


def _read_jsonl(path: Path, model):
    if not path.exists():
        return []
    return [model.model_validate_json(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def scan(query: str | None = None, region: str | None = None, companies: list[str] | None = None,
         use_llm: bool = True, refresh: bool = False, log=print) -> dict:
    """Run the full pipeline. A custom query/region costs 1 Adzuna call per query (cached after)."""
    load_dotenv()
    runlog = RunLog()
    runlog.count("mode_" + ("query" if query or region else "company_list" if companies else "config"))

    # 1) SOURCE
    src_cfg = copy.deepcopy(cfg("sources"))
    if query or region:
        a = src_cfg["sources"]["adzuna"]
        if query:
            a["queries"] = [query]
        if region:
            a["where"] = region
        a["max_pages"] = 1
    log("1/4 Fetching documents ...")
    docs: list[Document] = []
    for source in build_sources(src_cfg, runlog, use_cache=not refresh):
        try:
            docs.extend(source.fetch())
        except Exception as e:
            runlog.error(source.name, f"crashed: {type(e).__name__}: {e}")
    runlog.count("documents_total", len(docs))
    _write_jsonl(DATA / "docs" / "latest.jsonl", docs)

    # 2) EXTRACT (signal detection)
    log(f"2/4 Detecting signals in {len(docs)} documents ...")
    matches = run_detection(docs, load_signals("config/signals.yaml"), cfg("detection"), runlog, use_llm=use_llm)
    _write_jsonl(DATA / "matches" / "latest.jsonl", matches)

    # 3) RESOLVE
    log("3/4 Resolving companies and applying the ICP filter ...")
    sec = SecEdgarSource({}, runlog)
    headers = {"User-Agent": os.getenv("SEC_USER_AGENT", "")}

    def filing_text(d):
        try:
            return html_to_text(sec.get_text(d.url, headers=headers))
        except Exception as e:
            runlog.error("sec_edgar", f"could not read filing {d.url}: {e}")
            return ""

    comps, rmatches = resolve(docs, matches, cfg("icp"), cfg("firmographics"), runlog, filing_text)
    _write_jsonl(DATA / "resolved" / "companies.jsonl", comps)
    _write_jsonl(DATA / "resolved" / "matches.jsonl", rmatches)

    # 4) SCORE + hand-off
    log("4/4 Scoring and ranking ...")
    ranked = rank(comps, rmatches, cfg("scoring"))
    add_handoff(ranked, rmatches, docs)
    if companies:
        ranked = filter_companies(ranked, companies, runlog)
        for i, s in enumerate(ranked, 1):
            s.rank = i
    _write_jsonl(DATA / "scored" / "companies.jsonl", ranked)

    # OUTPUT
    export(ranked, rmatches)
    runlog.count("companies_ranked", len(ranked))
    for t in ("Hot", "Warm", "Watch"):
        runlog.count(f"tier_{t.lower()}", sum(s.tier == t for s in ranked))
    path = runlog.save()
    log(f"Done. Run log: {path}")
    return {"run_id": runlog.run_id, "companies": len(ranked), "run_log": runlog.to_dict()}


def add_handoff(ranked: list[ScoredCompany], matches: list[Match], docs: list[Document]) -> None:
    hcfg = cfg("handoff")
    by_doc = {d.doc_id: d for d in docs}
    by_c: dict[str, list[Match]] = {}
    for m in matches:
        by_c.setdefault(m.company_id, []).append(m)
    for s in ranked:
        h = handoff(s.signals[0].signal_id, by_c.get(s.company.company_id, []), by_doc, hcfg)
        s.persona, s.outreach = h["persona"], h["outreach"]


def filter_companies(ranked: list[ScoredCompany], wanted: list[str], runlog: RunLog) -> list[ScoredCompany]:
    """Company-list mode: keep only the companies asked for (by name or domain)."""
    cleaner = NameCleaner(cfg("icp").get("names", {}))
    keep = []
    for w in wanted:
        w = w.strip()
        if not w:
            continue
        hit = [s for s in ranked if (s.company.domain and s.company.domain.lower() == w.lower().removeprefix("www."))
               or cleaner.same(cleaner.key(w), cleaner.key(s.company.name))]
        if not hit:
            runlog.count("company_list_not_found")
            runlog.error("company_list", f"'{w}' has no signals in the current data")
        keep.extend(h for h in hit if h not in keep)
    return keep


def export(ranked: list[ScoredCompany], matches: list[Match]) -> None:
    EXPORTS.mkdir(parents=True, exist_ok=True)
    by_id = {s.company.company_id: s for s in ranked}
    (EXPORTS / "companies.csv").write_text(to_csv([company_row(s) for s in ranked], COMPANY_COLUMNS),
                                           encoding="utf-8-sig")  # utf-8-sig opens cleanly in Excel
    ev = [evidence_row(m, by_id[m.company_id]) for m in matches if m.company_id in by_id]
    (EXPORTS / "evidence.csv").write_text(to_csv(ev, EVIDENCE_COLUMNS), encoding="utf-8-sig")
    (EXPORTS / "companies.json").write_text(to_json(ranked, matches), encoding="utf-8")


# ---------- read results (API + UI) ----------

def load_ranked() -> list[ScoredCompany]:
    return _read_jsonl(DATA / "scored" / "companies.jsonl", ScoredCompany)


def load_matches() -> list[Match]:
    return _read_jsonl(DATA / "resolved" / "matches.jsonl", Match)


def load_all_companies() -> list[Company]:
    return _read_jsonl(DATA / "resolved" / "companies.jsonl", Company)


def lookup_domain(domain: str) -> dict:
    """Single-company lookup: a domain -> its signals (even if it is outside the ICP)."""
    d = domain.strip().lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").strip("/")
    ranked = {s.company.company_id: s for s in load_ranked()}
    comp = next((c for c in load_all_companies() if (c.domain or "").lower() == d), None)
    if comp is None:
        return {"found": False, "domain": d,
                "message": "No company with this domain in the current data. Run a scan that covers it."}
    ms = [m for m in load_matches() if m.company_id == comp.company_id]
    s = ranked.get(comp.company_id)
    return {"found": True, "domain": d, "company": comp.model_dump(), "in_icp": comp.in_icp,
            "score": s.score if s else None, "tier": s.tier if s else None,
            "breakdown": s.breakdown if s else [], "persona": s.persona if s else None,
            "outreach": s.outreach if s else None,
            "signals": [m.model_dump() for m in ms]}


def recent_runs(n: int = 10) -> list[dict]:
    import json
    files = sorted((DATA / "runs").glob("*.json"), reverse=True)[:n]
    return [json.loads(f.read_text(encoding="utf-8")) for f in files]
