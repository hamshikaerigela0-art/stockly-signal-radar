"""ICP filter: US + manufacturing (NAICS 31-33) + ~50-5,000 employees. Every setting is in config/icp.yaml.
Each decision keeps its reasons, so a rep can see WHY a company is in or out."""

import re

from app.models import Company, Document

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA",
    "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC", "PR",
}
NON_US = re.compile(r"\b(canada|mexico|united kingdom|uk|india|china|germany|ontario|quebec|british columbia|"
                    r"alberta)\b", re.IGNORECASE)

# "approximately 1,200 full-time employees" in a 10-K
_EMPLOYEES = re.compile(
    r"\b(?:employ(?:ed|s)?|had|have|workforce of)\b[^.]{0,80}?\b(?:approximately |about |over |more than )?"
    r"(\d{1,3}(?:,\d{3})+|\d{2,6})\s+(?:full[- ]time\s+|total\s+|global\s+)?(?:employees|associates|team members)",
    re.IGNORECASE)


def employees_from_filing(text: str) -> int | None:
    m = _EMPLOYEES.search(text or "")
    return int(m.group(1).replace(",", "")) if m else None


def doc_country(doc: Document) -> str | None:
    if NON_US.search(doc.location or ""):
        return "NON-US"
    if doc.country:
        return doc.country.upper()
    states = (doc.extra or {}).get("biz_states") or []
    if any(s in US_STATES for s in states):
        return "US"
    loc = doc.location or ""
    if any(re.search(rf"\b{s}\b", loc) for s in US_STATES):
        return "US"
    return None


def manufacturing_evidence(company_name: str, docs: list[Document], cfg: dict) -> list[str]:
    ev = []
    lo, hi = cfg.get("sec_sic_range", [2000, 3999])
    for d in docs:
        for sic in (d.extra or {}).get("sics", []) or []:
            if lo <= int(sic) <= hi:
                ev.append(f"SEC SIC code {sic} (manufacturing)")
        if (d.extra or {}).get("category") in cfg.get("adzuna_categories", []):
            ev.append(f"Adzuna category '{d.extra['category']}'")
    text = " ".join(d.text for d in docs).lower()
    for t in cfg.get("text_terms", []):
        if re.search(rf"\b{re.escape(t.lower())}\b", text):
            ev.append(f"job text mentions '{t}'")
    name = company_name.lower()
    for t in cfg.get("name_terms", []):
        if re.search(rf"\b{re.escape(t)}\b", name):
            ev.append(f"name contains '{t}'")
    return list(dict.fromkeys(ev))  # unique, keep order


def apply_icp(c: Company, cfg: dict, not_mfg_terms: list[str]) -> None:
    icp = cfg
    reasons, ok = [], True

    if c.country in icp.get("countries", ["US"]):
        reasons.append(f"country {c.country}")
    else:
        ok = False
        reasons.append(f"OUT: country {c.country or 'unknown'}")

    if any(t in c.name.lower() for t in not_mfg_terms):
        c.is_manufacturing = False
        c.industry_evidence.append("name says not a manufacturer")
    if icp.get("require_manufacturing", True) and not c.is_manufacturing:
        ok = False
        reasons.append("OUT: no evidence of manufacturing")
    elif c.is_manufacturing:
        reasons.append("manufacturing: " + "; ".join(c.industry_evidence[:2]))

    lo, hi = icp.get("min_employees", 50), icp.get("max_employees", 5000)
    if c.employees is None:
        if icp.get("allow_unknown_size", True):
            reasons.append("size unknown (kept, flagged)")
        else:
            ok = False
            reasons.append("OUT: size unknown")
    elif lo <= c.employees <= hi:
        reasons.append(f"{c.employees:,} employees ({c.employees_source})")
    else:
        ok = False
        reasons.append(f"OUT: {c.employees:,} employees, outside {lo:,}-{hi:,} ({c.employees_source})")

    c.in_icp = ok
    c.icp_reasons = reasons
