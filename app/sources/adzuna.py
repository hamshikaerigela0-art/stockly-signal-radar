"""Adzuna job search API (official, free key). https://developer.adzuna.com
Note: Adzuna returns only a SHORT snippet of each job description."""

import os

from app.models import Document
from app.sources.base import BaseSource, SourceError
from app.utils.text import html_to_line, html_to_text

API = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"


class AdzunaSource(BaseSource):
    """Job source #1: searches US job postings on Adzuna by phrase (free plan: 25 calls in total)."""

    name = "adzuna"
    source_type = "job_posting"
    min_interval = 1.0

    def fetch(self) -> list[Document]:
        """For each query in config/sources.yaml, fetch result pages and turn every job into a Document.

        Needs ADZUNA_APP_ID / ADZUNA_APP_KEY in .env. Skips duplicate job ids.
        The description is only a short snippet, so it is marked as truncated.
        """
        app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
        if not app_id or not app_key:
            self.runlog.error(self.name, "ADZUNA_APP_ID / ADZUNA_APP_KEY missing in .env")
            return []

        country = self.cfg.get("country", "us")
        per_page = self.cfg.get("results_per_page", 50)
        docs, seen = [], set()

        for query in self.cfg.get("queries", []):
            for page in range(1, self.cfg.get("max_pages", 1) + 1):
                params = {
                    "app_id": app_id,
                    "app_key": app_key,
                    "what_phrase": query,
                    "results_per_page": per_page,
                    "max_days_old": self.cfg.get("max_days_old", 60),
                    "content-type": "application/json",
                }
                if self.cfg.get("where"):          # region, e.g. "Ohio" (run mode: scan by region)
                    params["where"] = self.cfg["where"]
                try:
                    data = self.get_json(API.format(country=country, page=page), params)
                except SourceError as e:
                    self.runlog.error(self.name, f"query '{query}' page {page}: {e}")
                    break

                results = data.get("results", [])
                for r in results:
                    job_id = str(r.get("id"))
                    if job_id in seen:
                        continue
                    seen.add(job_id)
                    docs.append(Document(
                        doc_id=f"adzuna:{job_id}",
                        source=self.name,
                        source_type=self.source_type,
                        company_name=((r.get("company") or {}).get("display_name") or "").strip(),
                        title=html_to_line(r.get("title")),
                        url=r.get("redirect_url", ""),
                        published_at=(r.get("created") or "")[:10] or None,
                        location=(r.get("location") or {}).get("display_name"),
                        country=country.upper(),
                        text=html_to_text((r.get("description") or "").replace("\\n", "\n")),
                        extra={
                            "query": query,
                            "category": (r.get("category") or {}).get("tag"),
                            "description_truncated": True,
                        },
                    ))
                if len(results) < per_page:
                    break  # no more pages

        self.runlog.add(self.name, "docs", len(docs))
        return docs
