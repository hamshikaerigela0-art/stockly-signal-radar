"""Output rows for the company list and the drill-down, and CSV / JSON export."""

import csv
import io
import json

from app.models import Match
from app.score.scorer import ScoredCompany

COMPANY_COLUMNS = ["rank", "company", "domain", "location", "score", "tier", "signals", "top_signals",
                   "stockly_modules", "last_seen", "buyer_persona", "outreach_angle", "employees",
                   "icp_notes", "sources"]

EVIDENCE_COLUMNS = ["company", "domain", "signal", "strength", "match_type", "evidence_quote", "source_type",
                    "source_url", "date_posted", "confidence", "reason", "stockly_alignment", "detector"]


def company_row(s: ScoredCompany) -> dict:
    c = s.company
    return {
        "rank": s.rank,
        "company": c.name,
        "domain": c.domain or "",
        "location": c.location or "",
        "score": s.score,
        "tier": s.tier,
        "signals": len(s.signals),
        "top_signals": "; ".join(x.signal_name for x in s.signals[:3]),
        "stockly_modules": "; ".join(s.stockly_modules),
        "last_seen": s.last_seen or "",
        "buyer_persona": s.persona or "",
        "outreach_angle": s.outreach or "",
        "employees": c.employees if c.employees is not None else "unknown",
        "icp_notes": "; ".join(c.icp_reasons),
        "sources": "; ".join(c.sources),
    }


def evidence_row(m: Match, s: ScoredCompany | None) -> dict:
    return {
        "company": s.company.name if s else m.company_name,
        "domain": (s.company.domain if s else m.company_domain) or "",
        "signal": m.signal_name,
        "strength": m.strength,
        "match_type": m.match_type,
        "evidence_quote": m.evidence_quote,
        "source_type": m.source_type,
        "source_url": m.source_url,
        "date_posted": m.published_at or "",
        "confidence": m.confidence,
        "reason": m.reason,
        "stockly_alignment": "; ".join(m.stockly_alignment),
        "detector": m.detector,
    }


def to_csv(rows: list[dict], columns: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def to_json(ranked: list[ScoredCompany], matches: list[Match]) -> str:
    """Full export: each company with its row, score breakdown and evidence."""
    by_c: dict[str, list[Match]] = {}
    for m in matches:
        by_c.setdefault(m.company_id, []).append(m)
    out = []
    for s in ranked:
        row = company_row(s)
        row["score_breakdown"] = s.breakdown
        row["evidence"] = [
            {"company": s.company.name, "domain": s.company.domain, "signal_id": m.signal_id,
             "strength": m.strength, "match_type": m.match_type, "evidence_quote": m.evidence_quote,
             "source_type": m.source_type, "source_url": m.source_url, "published_at": m.published_at,
             "confidence": m.confidence, "reason": m.reason, "stockly_alignment": m.stockly_alignment}
            for m in by_c.get(s.company.company_id, [])
        ]
        out.append(row)
    return json.dumps(out, indent=2, ensure_ascii=False)
