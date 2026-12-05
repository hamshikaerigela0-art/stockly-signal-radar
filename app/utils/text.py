import html
import re
import warnings

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

# SEC filings are XHTML; parsing them as HTML is fine, so hide this warning.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

try:
    import lxml  # noqa: F401
    _PARSER = "lxml"
except ImportError:
    _PARSER = "html.parser"


def html_to_text(raw: str | None) -> str:
    """HTML -> clean plain text, one block per line.
    Greenhouse sends HTML that is itself HTML-escaped, so we unescape first."""
    if not raw:
        return ""
    raw = html.unescape(raw)
    soup = BeautifulSoup(raw, _PARSER)
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text("\n")
    lines = (re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def html_to_line(raw: str | None) -> str:
    """HTML -> one clean line (for titles like '<strong>Material</strong> Planner')."""
    return re.sub(r"\s+", " ", BeautifulSoup(html.unescape(raw or ""), _PARSER).get_text(" ")).strip()


def extract_passages(text: str, terms: list[str], max_passages: int, min_len: int = 80) -> list[str]:
    """Keep only paragraphs that mention one of the terms (used for long 10-K/10-Q filings)."""
    terms_l = [t.lower() for t in terms]
    out, seen = [], set()
    for para in text.split("\n"):
        p = para.strip()
        if len(p) < min_len or p in seen:
            continue
        low = p.lower()
        if any(t in low for t in terms_l):
            out.append(p)
            seen.add(p)
            if len(out) >= max_passages:
                break
    return out