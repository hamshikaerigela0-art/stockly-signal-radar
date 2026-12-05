"""Find a company's web domain from its own documents (emails or URLs in the text)."""

import re
from collections import Counter

_DOMAIN = re.compile(r"(?:https?://)?(?:www\.)?(?:[\w-]+@)?([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|us|co|io|biz))\b",
                     re.IGNORECASE)
# job boards and common services are never the employer's domain
_IGNORE = ("adzuna", "greenhouse", "lever.co", "linkedin", "indeed", "glassdoor", "workday", "myworkdayjobs",
           "icims", "gmail", "yahoo", "outlook", "hotmail", "e-verify", "eeoc", "dol.gov", "sec.gov",
           "ziprecruiter", "monster", "careerbuilder", "google", "facebook", "twitter", "youtube", "instagram")


def find_domain(texts: list[str], name_words: list[str]) -> str | None:
    """Return a domain seen in the texts whose name part matches the company name."""
    seen = Counter()
    for t in texts:
        for d in _DOMAIN.findall(t or ""):
            d = d.lower()
            if not any(x in d for x in _IGNORE):
                seen[d] += 1
    for d, _ in seen.most_common():
        label = d.split(".")[-2]                      # "careers.acmemfg.com" -> "acmemfg"
        joined = "".join(name_words)
        first = name_words[0] if name_words else ""
        if joined and (label == joined or joined.startswith(label) and len(label) >= 4
                       or len(first) >= 4 and label.startswith(first)):
            return ".".join(d.split(".")[-2:])   # "careers.acmemfg.com" -> "acmemfg.com"
    return None
