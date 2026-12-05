"""Greenhouse public Job Board API (no key, public by design).
https://developers.greenhouse.io/job-board.html
Gives the FULL job description, which is best for evidence quotes."""

from app.models import Document
from app.sources.base import BaseSource, SourceError
from app.utils.text import html_to_text

API = "https://boards-api.greenhouse.io/v1/boards/{token}"


class GreenhouseSource(BaseSource):
    """Job source #2: reads the public job boards of companies listed in config/sources.yaml."""

    name = "greenhouse"
    source_type = "job_posting"

    def fetch(self) -> list[Document]:
        """For each board token, download all jobs with full descriptions and return them as Documents.

        Jobs whose title does not match `title_filter` are skipped. A failing board is logged, not fatal.
        """
        docs = []
        for board in self.cfg.get("boards", []):
            token = board["token"]
            try:
                info = self.get_json(API.format(token=token))
                data = self.get_json(API.format(token=token) + "/jobs", {"content": "true"})
            except SourceError as e:
                self.runlog.error(self.name, f"board '{token}': {e}")
                continue

            company = board.get("company") or info.get("name") or token
            for j in data.get("jobs", []):
                if not self.title_ok(j.get("title", "")):
                    self.runlog.count("greenhouse_skipped_title")
                    continue
                published = j.get("first_published") or j.get("updated_at") or ""
                docs.append(Document(
                    doc_id=f"greenhouse:{token}:{j['id']}",
                    source=self.name,
                    source_type=self.source_type,
                    company_name=company,
                    company_domain=board.get("domain"),
                    title=j.get("title", ""),
                    url=j.get("absolute_url", ""),
                    published_at=published[:10] or None,
                    location=(j.get("location") or {}).get("name"),
                    text=html_to_text(j.get("content")),
                    extra={"board": token},
                ))

        self.runlog.add(self.name, "docs", len(docs))
        return docs
