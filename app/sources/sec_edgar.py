"""SEC EDGAR full-text search (official, free). Non-job source.
SEC rules: send a User-Agent with your email, stay under 10 requests/second.
https://www.sec.gov/os/accessing-edgar-data

Filings are very long, so we keep only the paragraphs that mention our terms.
The full raw filing is still saved in the cache."""

import os
import re
from datetime import date, timedelta

from app.models import Document
from app.sources.base import BaseSource, SourceError
from app.utils.text import extract_passages, html_to_text

SEARCH = "https://efts.sec.gov/LATEST/search-index"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/{filename}"


def clean_company_name(display_name: str) -> str:
    """Remove ticker and CIK brackets from an EDGAR name."""
    # "ACME CORP  (ACME)  (CIK 0000123456)" -> "ACME CORP"
    return re.sub(r"\s*\(.*?\)", "", display_name or "").strip()


class SecEdgarSource(BaseSource):
    """Non-job source: finds manufacturers' 10-K / 10-Q filings that mention our search terms."""

    name = "sec_edgar"
    source_type = "sec_filing"
    min_interval = 0.15  # < 10 requests per second

    def fetch(self) -> list[Document]:
        """Two parts: (1) search EDGAR and collect unique manufacturing filings (SIC 2000-3999),
        (2) download each filing and keep only the paragraphs with our terms, as one Document per filing.

        Needs SEC_USER_AGENT (with an email) in .env, as SEC rules require.
        """
        ua = os.getenv("SEC_USER_AGENT")
        if not ua or "@" not in ua:
            self.runlog.error(self.name, "SEC_USER_AGENT missing in .env (must include your email)")
            return []
        headers = {"User-Agent": ua}

        forms = self.cfg.get("forms", ["10-K", "10-Q"])
        end = date.today()
        start = end - timedelta(days=self.cfg.get("lookback_days", 365))
        sic_lo, sic_hi = self.cfg.get("sic_range", [2000, 3999])
        max_hits = self.cfg.get("max_hits_per_query", 20)
        max_filings = self.cfg.get("max_filings", 60)

        # 1) search: collect unique filings
        filings: dict[tuple, dict] = {}
        for query in self.cfg.get("queries", []):
            got, offset = 0, 0
            while got < max_hits and len(filings) < max_filings:
                params = {
                    "q": query,
                    "forms": ",".join(forms),
                    "dateRange": "custom",
                    "startdt": start.isoformat(),
                    "enddt": end.isoformat(),
                    "from": offset,
                }
                try:
                    data = self.get_json(SEARCH, params, headers)
                except SourceError as e:
                    self.runlog.error(self.name, f"search '{query}': {e}")
                    break

                hits = (data.get("hits") or {}).get("hits", [])
                if not hits:
                    break
                offset += len(hits)

                for h in hits:
                    src = h.get("_source", {})
                    if src.get("file_type") and src["file_type"] not in forms:
                        continue  # skip exhibits, keep the main filing
                    sics = [int(s) for s in src.get("sics", []) if str(s).isdigit()]
                    if sics and not any(sic_lo <= s <= sic_hi for s in sics):
                        self.runlog.count("sec_skipped_non_manufacturing_sic")
                        continue
                    adsh = src.get("adsh")
                    filename = h.get("_id", "").split(":", 1)[-1]
                    if not (adsh and filename and src.get("ciks")):
                        continue
                    key = (adsh, filename)
                    if key not in filings:
                        filings[key] = {"src": src, "sics": sics, "queries": set()}
                        got += 1
                    filings[key]["queries"].add(query)
                    if got >= max_hits or len(filings) >= max_filings:
                        break

        # 2) download each filing and keep the relevant paragraphs
        terms = self.cfg.get("passage_terms", [])
        max_passages = self.cfg.get("max_passages", 40)
        docs = []
        for (adsh, filename), meta in filings.items():
            src = meta["src"]
            cik = str(int(src["ciks"][0]))
            url = ARCHIVE.format(cik=cik, adsh=adsh.replace("-", ""), filename=filename)
            try:
                raw = self.get_text(url, headers=headers)
            except SourceError as e:
                self.runlog.error(self.name, f"filing {adsh}: {e}")
                continue

            passages = extract_passages(html_to_text(raw), terms, max_passages)
            if not passages:
                self.runlog.count("sec_no_relevant_passages")
                continue

            docs.append(Document(
                doc_id=f"sec:{adsh}:{filename}",
                source=self.name,
                source_type=self.source_type,
                company_name=clean_company_name((src.get("display_names") or [""])[0]),
                title=f"{src.get('form', '')} filed {src.get('file_date', '')}",
                url=url,
                published_at=src.get("file_date"),
                location=(src.get("biz_locations") or [None])[0],
                text="\n\n".join(passages),
                extra={
                    "cik": cik,
                    "form": src.get("form"),
                    "sics": meta["sics"],
                    "biz_states": src.get("biz_states"),
                    "matched_queries": sorted(meta["queries"]),
                },
            ))

        self.runlog.add(self.name, "docs", len(docs))
        return docs
