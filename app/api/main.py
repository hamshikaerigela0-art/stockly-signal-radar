"""Signal Radar API.

Start:  uvicorn app.api.main:app --reload
Docs:   http://127.0.0.1:8000/docs

  POST /scans                       start a scan (runs in the background)
  GET  /scans/{run_id}              scan status + run log
  GET  /companies                   ranked list, filters: tier, signal, source
  GET  /companies/{id_or_domain}/signals   one company's evidence + score breakdown
  GET  /lookup?domain=acme.com      single-company lookup
  GET  /export?format=csv|json      download the ranked list
  GET  /runs                        recent run logs
"""

import threading
import uuid

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app import pipeline
from app.output.export import COMPANY_COLUMNS, company_row, to_csv, to_json

app = FastAPI(title="Stockly Signal Radar", version="1.0")
SCANS: dict[str, dict] = {}


class ScanRequest(BaseModel):
    query: str | None = None          # e.g. "material planner"  (costs 1 Adzuna call, cached after)
    region: str | None = None         # e.g. "Ohio"
    companies: list[str] | None = None  # names or domains
    use_llm: bool = True


@app.post("/scans")
def start_scan(req: ScanRequest):
    if any(s["status"] == "running" for s in SCANS.values()):
        raise HTTPException(409, "A scan is already running.")
    scan_id = uuid.uuid4().hex[:8]
    SCANS[scan_id] = {"status": "running", "log": []}

    def work():
        try:
            res = pipeline.scan(req.query, req.region, req.companies, req.use_llm,
                                log=SCANS[scan_id]["log"].append)
            SCANS[scan_id].update(status="done", result=res)
        except Exception as e:
            SCANS[scan_id].update(status="failed", error=f"{type(e).__name__}: {e}")

    threading.Thread(target=work, daemon=True).start()
    return {"scan_id": scan_id, "status": "running"}


@app.get("/scans/{scan_id}")
def scan_status(scan_id: str):
    if scan_id not in SCANS:
        raise HTTPException(404, "Unknown scan id.")
    return SCANS[scan_id]


@app.get("/companies")
def list_companies(tier: str | None = None, signal: str | None = None, source: str | None = None,
                   limit: int = Query(100, le=1000)):
    rows = []
    matches = pipeline.load_matches()
    for s in pipeline.load_ranked():
        if tier and s.tier.lower() != tier.lower():
            continue
        if signal and signal not in {x.signal_id for x in s.signals}:
            continue
        if source and source not in s.company.sources:
            continue
        rows.append(company_row(s) | {"company_id": s.company.company_id})
    return {"count": len(rows), "companies": rows[:limit], "matches_total": len(matches)}


@app.get("/companies/{key}/signals")
def company_signals(key: str):
    ranked = pipeline.load_ranked()
    s = next((x for x in ranked if x.company.company_id == key or (x.company.domain or "") == key.lower()), None)
    if not s:
        raise HTTPException(404, "Company not in the ranked list. Try /lookup?domain=...")
    ms = [m.model_dump() for m in pipeline.load_matches() if m.company_id == s.company.company_id]
    return {"company": company_row(s), "score_breakdown": s.breakdown,
            "handoff": {"persona": s.persona, "outreach": s.outreach}, "signals": ms}


@app.get("/lookup")
def lookup(domain: str):
    return pipeline.lookup_domain(domain)


@app.get("/export")
def export(format: str = "csv"):
    ranked = pipeline.load_ranked()
    if format == "json":
        return PlainTextResponse(to_json(ranked, pipeline.load_matches()), media_type="application/json")
    return PlainTextResponse(to_csv([company_row(s) for s in ranked], COMPANY_COLUMNS), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=signal_radar_companies.csv"})


@app.get("/runs")
def runs(n: int = 10):
    return pipeline.recent_runs(n)
