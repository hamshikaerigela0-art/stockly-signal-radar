"""Company resolution: one record per real company, evidence merged across sources, ICP applied.

Steps:
 1. Staffing agencies and anonymous posters: resolve to the named employer, or drop.
 2. Group documents by cleaned name ("ACME Mfg. Inc." = "Acme Manufacturing").
 3. Fill each company: display name, domain, country, size, manufacturing evidence.
 4. Apply manual facts from config/firmographics.yaml (they win).
 5. Apply the ICP filter, keeping the reasons.
 6. Point every match at its company_id.
"""

import re
from collections import Counter, defaultdict

from app.models import Company, Document, Match
from app.resolve.domains import find_domain
from app.resolve.icp import NON_US, apply_icp, doc_country, employees_from_filing, manufacturing_evidence
from app.resolve.names import NameCleaner, display_name
from app.resolve.staffing import StaffingFilter
from app.runlog import RunLog


def resolve(docs: list[Document], matches: list[Match], cfg: dict, firmo: dict, runlog: RunLog,
            filing_text=None) -> tuple[list[Company], list[Match]]:
    """filing_text(doc) -> full raw text of an SEC filing (from cache), used to read headcount."""
    cleaner = NameCleaner(cfg.get("names", {}))
    staffing = StaffingFilter(cfg.get("staffing", {}))

    # 1) staffing agencies / anonymous names
    employer_of: dict[str, str] = {}
    for d in docs:
        name = d.company_name
        if staffing.is_anonymous(name):
            runlog.count("dropped_anonymous_employer")
            continue
        if staffing.is_agency(name):
            real = staffing.real_employer(d)
            if real and not staffing.is_agency(real):
                employer_of[d.doc_id] = real
                runlog.count("staffing_resolved_to_employer")
            else:
                runlog.count("staffing_dropped")
            continue
        employer_of[d.doc_id] = name

    # 2) group by cleaned name (exact key first, then fuzzy merge)
    groups: dict[str, list[Document]] = defaultdict(list)
    keys: list[str] = []
    for d in docs:
        if d.doc_id not in employer_of:
            continue
        k = cleaner.key(employer_of[d.doc_id])
        target = next((x for x in keys if cleaner.same(k, x)), None)
        if target is None:
            keys.append(k)
            target = k
        groups[target].append(d)
    runlog.count("raw_company_names", len({employer_of[d] for d in employer_of}))
    runlog.count("companies_after_merge", len(groups))

    # manual facts, looked up by cleaned name
    manual = {cleaner.key(n): v or {} for n, v in (firmo.get("companies") or {}).items()}

    companies: list[Company] = []
    cid_of_doc: dict[str, str] = {}
    for k, gdocs in groups.items():
        names = [employer_of[d.doc_id] for d in gdocs]
        cid = re.sub(r"[^a-z0-9]+", "-", k).strip("-")
        c = Company(company_id=cid, name=display_name(names), aliases=sorted(set(names)),
                    doc_ids=[d.doc_id for d in gdocs], sources=sorted({d.source for d in gdocs}))

        # domain: from board config first, then from the company's own text
        dom = next((d.company_domain for d in gdocs if d.company_domain), None)
        if dom:
            c.domain, c.domain_source = dom, "source config"
        else:
            found = find_domain([d.text for d in gdocs], cleaner.words(c.name))
            if found:
                c.domain, c.domain_source = found, "found in posting text"

        # location and country: most common across documents
        locs = [d.location for d in gdocs if d.location]
        c.location = Counter(locs).most_common(1)[0][0] if locs else None
        countries = [x for x in (doc_country(d) for d in gdocs) if x]
        c.country = Counter(countries).most_common(1)[0][0] if countries else None
        if NON_US.search(c.name):
            c.country = "NON-US"

        # size: headcount stated in the company's own 10-K
        if filing_text:
            for d in gdocs:
                if d.source_type == "sec_filing":
                    n = employees_from_filing(filing_text(d))
                    if n:
                        c.employees, c.employees_source = n, f"stated in {d.extra.get('form', 'SEC filing')}"
                        break

        c.industry_evidence = manufacturing_evidence(c.name, gdocs, cfg.get("manufacturing_evidence", {}))
        c.is_manufacturing = bool(c.industry_evidence)

        # manual facts win
        m = manual.get(k)
        if m:
            for field in ("domain", "employees", "country", "location"):
                if m.get(field) is not None:
                    setattr(c, field, m[field])
            if m.get("employees") is not None:
                c.employees_source = m.get("employees_source", "config/firmographics.yaml")
            if m.get("domain"):
                c.domain_source = "config/firmographics.yaml"
            if m.get("is_manufacturing") is not None:
                c.is_manufacturing = bool(m["is_manufacturing"])
                c.industry_evidence.insert(0, "set in config/firmographics.yaml")

        apply_icp(c, cfg.get("icp", {}), [t.lower() for t in cfg.get("not_manufacturing_name_terms", [])])
        companies.append(c)
        for d in gdocs:
            cid_of_doc[d.doc_id] = cid

    # 6) link matches to companies (matches from dropped docs are dropped too)
    out_matches = []
    for m in matches:
        cid = cid_of_doc.get(m.doc_id)
        if cid is None:
            runlog.count("matches_dropped_with_their_doc")
            continue
        out_matches.append(m.model_copy(update={"company_id": cid}))

    runlog.count("companies_in_icp", sum(c.in_icp for c in companies))
    return companies, out_matches
