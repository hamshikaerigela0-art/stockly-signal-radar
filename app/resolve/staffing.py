"""Staffing agencies: drop the posting, or resolve it to the real employer when the text names it."""

import re

from app.models import Document

# "our client, Acme Manufacturing, is ..."   /   "on behalf of Acme Manufacturing"
_CLIENT = re.compile(
    r"\b(?i:our client|on behalf of|hiring for|partnered with)\s*,?\s+"
    r"(?!(?i:a|an|the|one|this|our|leading|well|growing|large|global)\b)"
    r"([A-Z][A-Za-z0-9&.'\-]+(?:\s+[A-Z][A-Za-z0-9&.'\-]+){0,4})"
)


class StaffingFilter:
    def __init__(self, cfg: dict):
        self.agencies = [a.lower() for a in cfg.get("known_agencies", [])]
        self.terms = [t.lower() for t in cfg.get("name_terms", [])]
        self.anonymous = [t.lower() for t in cfg.get("anonymous_names", [])]

    def is_anonymous(self, name: str) -> bool:
        n = (name or "").strip().lower()
        return not n or any(n == a or n.startswith(a) for a in self.anonymous)

    def is_agency(self, name: str) -> bool:
        n = (name or "").lower()
        return any(a in n for a in self.agencies) or any(t in n for t in self.terms)

    def real_employer(self, doc: Document) -> str | None:
        m = _CLIENT.search(doc.text)
        return m.group(1).strip(" .,") if m else None
