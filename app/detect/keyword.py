"""Fast keyword pass: finds DIRECT mentions (the signal is stated in words)."""

from app.detect.signals import Signal
from app.detect.text_units import sentences, window
from app.models import Document, Match


def is_boilerplate(sentence: str, markers: list[str]) -> bool:
    low = sentence.lower()
    return any(m.lower() in low for m in markers)


def is_hypothetical(sentence: str, hedges: list[str], realized: list[str]) -> bool:
    """SEC risk-factor wording ("could result in...") is a possibility, not a pain that happened.
    A hedge word makes the sentence hypothetical unless it also says it already happened."""
    low = f" {sentence.lower()} "
    if any(r.lower() in low for r in realized):
        return False
    return any(f" {h.lower()} " in low for h in hedges)


def keyword_matches(doc: Document, signals: dict[str, Signal], boilerplate: list[str],
                    hedges: list[str] | None = None, realized: list[str] | None = None) -> list[Match]:
    found: dict[str, Match] = {}  # one match per signal per document
    doc_low = (doc.title + "\n" + doc.text).lower()
    for sent in sentences(doc.text):
        if is_boilerplate(sent, boilerplate):
            continue
        if doc.source_type == "sec_filing" and hedges and is_hypothetical(sent, hedges, realized or []):
            continue
        low = sent.lower()
        for sig in signals.values():
            if sig.id in found:
                continue
            if any(x.lower() in low for x in sig.exclude_context):
                continue
            if any(x.lower() in doc_low for x in sig.exclude_doc_context):
                continue
            for rx in sig.regexes:
                m = rx.search(sent)
                if not m:
                    continue
                found[sig.id] = Match(
                    doc_id=doc.doc_id,
                    company_name=doc.company_name,
                    company_domain=doc.company_domain,
                    signal_id=sig.id,
                    signal_name=sig.name,
                    strength=sig.strength,
                    match_type="direct",
                    evidence_quote=window(sent, m.start(), m.end()),
                    confidence=sig.direct_confidence,
                    reason=f'States "{m.group(0)}" directly.',
                    detector="keyword",
                    source=doc.source,
                    source_type=doc.source_type,
                    source_url=doc.url,
                    published_at=doc.published_at,
                    location=doc.location,
                    stockly_alignment=sig.stockly_alignment,
                )
                break
    return list(found.values())
