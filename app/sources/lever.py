"""Lever public Postings API (no key, public by design).
https://github.com/lever/postings-api"""

from datetime import datetime, timezone

from app.models import Document
from app.sources.base import BaseSource, SourceError
from app.utils.text import html_to_text

API = "https://api.lever.co/v0/postings/{slug}"


class LeverSource(BaseSource):
    """Job source #3: reads the public job boards (Lever) of companies listed in config/sources.yaml."""

    name = "lever"
    source_type = "job_posting"

    def fetch(self) -> list[Document]:
        """For each board, download all postings and return them as Documents.

        The text joins the description, the bullet lists (duties, requirements) and the closing note.
        Postings whose title does not match `title_filter` are skipped.
        """
        docs = []
        for board in self.cfg.get("boards", []):
            slug = board["token"]
            try:
                postings = self.get_json(API.format(slug=slug), {"mode": "json"})
            except SourceError as e:
                self.runlog.error(self.name, f"board '{slug}': {e}")
                continue

            for p in postings:
                title = p.get("text", "")
                if not self.title_ok(title):
                    self.runlog.count("lever_skipped_title")
                    continue

                parts = [p.get("descriptionPlain") or html_to_text(p.get("description"))]
                for block in p.get("lists", []):
                    parts.append(block.get("text", ""))
                    parts.append(html_to_text(block.get("content")))
                parts.append(p.get("additionalPlain") or html_to_text(p.get("additional")))
                text = "\n".join(x.strip() for x in parts if x and x.strip())

                created = p.get("createdAt")
                published = (datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat()
                             if created else None)

                docs.append(Document(
                    doc_id=f"lever:{slug}:{p.get('id')}",
                    source=self.name,
                    source_type=self.source_type,
                    company_name=board.get("company") or slug,
                    company_domain=board.get("domain"),
                    title=title,
                    url=p.get("hostedUrl", ""),
                    published_at=published,
                    location=(p.get("categories") or {}).get("location"),
                    country=p.get("country"),
                    text=text,
                    extra={"board": slug},
                ))

        self.runlog.add(self.name, "docs", len(docs))
        return docs
