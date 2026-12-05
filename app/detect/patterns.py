"""Pattern signals: found in the PATTERN of postings, not in the text of one posting.

"Difficulty hiring experienced planners":
  - several planner roles open at once at the same company, or
  - one planner role still open 90+ days after it was first posted.
The evidence quote is the job title (word for word from the source).
Company grouping here uses a simple name key; Step 3 does full company resolution."""

import re
from collections import defaultdict
from datetime import date

from app.detect.signals import Signal
from app.models import Document, Match

_SUFFIX = re.compile(r"\b(inc|llc|corp|corporation|co|company|ltd|the)\b\.?", re.IGNORECASE)


def company_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _SUFFIX.sub("", (name or "").lower()))


def _age_days(published: str | None, today: date) -> int | None:
    try:
        return (today - date.fromisoformat(published[:10])).days
    except (TypeError, ValueError):
        return None


def pattern_matches(docs: list[Document], signals: dict[str, Signal], today: date | None = None) -> list[Match]:
    today = today or date.today()
    out: list[Match] = []
    for sig in signals.values():
        p = sig.pattern
        if not p:
            continue
        title_rx = re.compile(p["title_regex"], re.IGNORECASE)

        by_company: dict[str, list[Document]] = defaultdict(list)
        for d in docs:
            if d.source_type == "job_posting" and d.company_name and title_rx.search(d.title):
                by_company[company_key(d.company_name)].append(d)

        for roles in by_company.values():
            titles = {d.title.strip().lower() for d in roles}
            old = [d for d in roles if (_age_days(d.published_at, today) or 0) >= p["min_posting_age_days"]]

            if len(roles) >= p["min_open_roles"]:
                reason = f"{len(roles)} planner roles open at once ({len(titles)} distinct titles)."
                evidence = roles
            elif old:
                reason = f"Planner role open {_age_days(old[0].published_at, today)}+ days."
                evidence = old[:1]
            else:
                continue

            for d in evidence:  # one row per posting, so each row has its own source URL
                out.append(Match(
                    doc_id=d.doc_id, company_name=d.company_name, company_domain=d.company_domain,
                    signal_id=sig.id, signal_name=sig.name, strength=sig.strength,
                    match_type="indirect", evidence_quote=d.title.strip(),
                    confidence=p.get("confidence", 0.75), reason=reason, detector="pattern",
                    source=d.source, source_type=d.source_type, source_url=d.url,
                    published_at=d.published_at, location=d.location,
                    stockly_alignment=sig.stockly_alignment,
                ))
    return out
