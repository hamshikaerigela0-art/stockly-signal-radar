"""Sales hand-off per company: likely buyer persona + one-line outreach angle built on the evidence."""

from app.models import Document, Match


def short_quote(quote: str, max_words: int = 14) -> str:
    words = quote.strip().rstrip(".").split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")


def best_match(matches: list[Match], signal_id: str) -> Match:
    """Strongest, freshest evidence for this signal. Job titles from pattern rows are not good hooks."""
    ms = [m for m in matches if m.signal_id == signal_id]
    text_ms = [m for m in ms if m.detector != "pattern"] or ms
    return max(text_ms, key=lambda m: (m.confidence, m.published_at or ""))


def handoff(top_signal_id: str, matches: list[Match], docs: dict[str, Document], cfg: dict) -> dict:
    rule = (cfg.get("signals") or {}).get(top_signal_id, {})
    m = best_match(matches, top_signal_id)
    doc = docs.get(m.doc_id)

    if m.detector == "pattern":
        hook = f"Saw you have several {m.evidence_quote} roles open."
    elif m.source_type == "sec_filing":
        form = (doc.extra.get("form") if doc else None) or "filing"
        hook = f'Saw in your {form}: "{short_quote(m.evidence_quote)}"'
    else:
        title = doc.title if doc else "planning"
        hook = f'Saw your {title} posting: "{short_quote(m.evidence_quote)}"'

    return {
        "persona": rule.get("persona", cfg.get("default_persona", "Materials Manager")),
        "outreach": f"{hook} {rule.get('pitch', '')}".strip(),
        "based_on": m.source_url,
    }
