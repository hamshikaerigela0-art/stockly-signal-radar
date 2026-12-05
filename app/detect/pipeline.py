"""Signal detection pipeline: keyword pass -> LLM pass -> quote check -> pattern signals."""

from concurrent.futures import ThreadPoolExecutor

from app.detect.keyword import is_hypothetical, keyword_matches
from app.detect.llm import LLMClient, build_prompt, is_candidate, parse_matches
from app.detect.patterns import pattern_matches
from app.detect.signals import Signal
from app.detect.text_units import quote_in_source
from app.models import Document, Match
from app.runlog import RunLog


def run_detection(docs: list[Document], signals: dict[str, Signal], cfg: dict,
                  runlog: RunLog, use_llm: bool = True) -> list[Match]:
    boilerplate = cfg.get("boilerplate_markers", [])

    # 1) keyword pass (direct)
    matches: list[Match] = []
    for d in docs:
        matches.extend(keyword_matches(d, signals, boilerplate,
                                       cfg.get("hypothetical_markers"), cfg.get("realized_markers")))
    runlog.count("matches_keyword", len(matches))
    have = {(m.doc_id, m.signal_id) for m in matches}

    # 2) LLM pass (indirect)
    llm_cfg = cfg.get("llm", {})
    if use_llm and llm_cfg.get("enabled", True):
        client = LLMClient(llm_cfg, runlog)
        if not client.ready:
            runlog.error("llm", f"no API key for provider '{client.provider}' in .env - LLM pass skipped")
        else:
            matches.extend(_llm_pass(docs, signals, llm_cfg, client, runlog, have,
                                     cfg.get("hypothetical_markers"), cfg.get("realized_markers")))

    # 3) pattern signals (from the pattern of postings)
    pat = pattern_matches(docs, signals)
    runlog.count("matches_pattern", len(pat))
    matches.extend(pat)

    runlog.count("matches_total", len(matches))
    return matches


def _llm_pass(docs, signals, llm_cfg, client, runlog, have, hedges=None, realized=None) -> list[Match]:
    terms = llm_cfg.get("trigger_terms", [])
    cands = [d for d in docs if is_candidate(d, terms)]
    # most relevant first, so the cost cap keeps the best documents
    cands.sort(key=lambda d: -sum(t.lower() in (d.title + " " + d.text).lower() for t in terms))
    cands = cands[: llm_cfg.get("max_docs", 200)]
    runlog.count("llm_candidate_docs", len(cands))
    print(f"LLM: {client.provider}/{client.model} on {len(cands)} documents "
          f"(about {len(cands) * max(client.min_gap, 2) // 60 + 1} min on first run, cached after) ...")

    state = {"ok": 0, "fail": 0}

    def work(doc: Document):
        if state["ok"] == 0 and state["fail"] >= 3:
            return doc, []  # fail fast: the first calls all failed (wrong model/key), don't wait for 200 more
        try:
            found = parse_matches(client.complete(build_prompt(doc, signals, llm_cfg.get("max_chars_per_doc", 6000))))
            state["ok"] += 1
            return doc, found
        except Exception as e:  # one bad call must not stop the run
            state["fail"] += 1
            runlog.error("llm", f"{doc.doc_id}: {str(e)[:300]}")
            return doc, []

    with ThreadPoolExecutor(max_workers=client.workers) as pool:
        results = list(pool.map(work, cands))

    out: list[Match] = []
    min_conf = llm_cfg.get("min_confidence", 0.6)
    for doc, items in results:
        for it in items:
            sig = signals.get(str(it.get("signal_id", "")))
            quote = str(it.get("quote", "")).strip()
            try:
                conf = float(it.get("confidence", 0))
            except (TypeError, ValueError):
                conf = 0.0
            if not sig:
                runlog.count("llm_rejected_unknown_signal")
                continue
            if not quote_in_source(quote, doc.title, doc.text):
                runlog.count("llm_rejected_quote_not_in_source")  # no quote, no signal
                continue
            if doc.source_type == "sec_filing" and hedges and is_hypothetical(quote, hedges, realized or []):
                runlog.count("llm_rejected_hypothetical")  # risk-factor "could..." wording is not real pain
                continue
            if conf < min_conf:
                runlog.count("llm_rejected_low_confidence")
                continue
            if (doc.doc_id, sig.id) in have:
                runlog.count("llm_duplicate_of_keyword")
                continue
            have.add((doc.doc_id, sig.id))
            mt = "direct" if it.get("match_type") == "direct" else "indirect"
            out.append(Match(
                doc_id=doc.doc_id, company_name=doc.company_name, company_domain=doc.company_domain,
                signal_id=sig.id, signal_name=sig.name, strength=sig.strength,
                match_type=mt, evidence_quote=quote, confidence=round(min(conf, 1.0), 2),
                reason=str(it.get("reason", "")).strip()[:200], detector="llm",
                source=doc.source, source_type=doc.source_type, source_url=doc.url,
                published_at=doc.published_at, location=doc.location,
                stockly_alignment=sig.stockly_alignment,
            ))
    runlog.count("matches_llm", len(out))
    return out