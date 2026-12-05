"""Signal Radar UI (Streamlit).

Start:  streamlit run ui/app.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so "app" can be imported

import pandas as pd
import streamlit as st

from app import pipeline
from app.output.export import COMPANY_COLUMNS, company_row, to_csv, to_json

st.set_page_config(page_title="Stockly Signal Radar", layout="wide")
st.title("Stockly Signal Radar")
st.caption("Manufacturing companies showing buying signals for Stockly. Every signal has a word-for-word quote and a source link.")

tab_run, tab_list, tab_drill, tab_lookup, tab_log = st.tabs(
    ["Run scan", "Companies", "Company drill-down", "Domain lookup", "Run log"])

# ---------------- Run panel ----------------
with tab_run:
    st.subheader("Start a scan")
    mode = st.radio("Mode", ["Default scan (config)", "Search query / region", "Company list"], horizontal=True)
    query = region = None
    companies = None
    if mode == "Search query / region":
        query = st.text_input("Search query", placeholder="material planner") or None
        region = st.text_input("Region (optional)", placeholder="Ohio") or None
        st.warning("A new query or region uses 1 Adzuna API call (free plan: 25 calls total). Same query again = cache, no call.")
    elif mode == "Company list":
        raw = st.text_area("Company names or domains, one per line", placeholder="Acme Manufacturing\nboltind.com")
        companies = [x.strip() for x in raw.splitlines() if x.strip()] or None
    use_llm = st.checkbox("Use LLM for indirect signals", value=True,
                          help="First run on new documents is slow on the free Gemini tier; cached runs are instant.")
    if st.button("Run scan", type="primary"):
        box = st.empty()
        lines: list[str] = []

        def log(msg):
            lines.append(msg)
            box.code("\n".join(lines))

        with st.spinner("Scanning ..."):
            res = pipeline.scan(query, region, companies, use_llm, log=log)
        c = res["run_log"]["counters"]
        st.success(f"Done: {res['companies']} companies ranked "
                   f"(Hot {c.get('tier_hot', 0)}, Warm {c.get('tier_warm', 0)}, Watch {c.get('tier_watch', 0)}).")

ranked = pipeline.load_ranked()
matches = pipeline.load_matches()

# ---------------- Company list ----------------
with tab_list:
    if not ranked:
        st.info("No results yet. Run a scan first.")
    else:
        all_signals = sorted({x.signal_name for s in ranked for x in s.signals})
        all_sources = sorted({src for s in ranked for src in s.company.sources})
        c1, c2, c3 = st.columns(3)
        f_tier = c1.multiselect("Tier", ["Hot", "Warm", "Watch"], default=["Hot", "Warm"])
        f_signal = c2.multiselect("Signal", all_signals)
        f_source = c3.multiselect("Source", all_sources)
        rows = []
        for s in ranked:
            if f_tier and s.tier not in f_tier:
                continue
            if f_signal and not set(f_signal) & {x.signal_name for x in s.signals}:
                continue
            if f_source and not set(f_source) & set(s.company.sources):
                continue
            rows.append(company_row(s))
        st.write(f"**{len(rows)}** companies")
        cols = ["rank", "company", "domain", "location", "score", "tier", "signals", "top_signals",
                "stockly_modules", "last_seen"]
        st.dataframe(pd.DataFrame(rows, columns=COMPANY_COLUMNS)[cols], hide_index=True, width="stretch")
        d1, d2 = st.columns(2)
        d1.download_button("Export CSV", to_csv(rows, COMPANY_COLUMNS), "signal_radar_companies.csv", "text/csv")
        keep = {r["company"] for r in rows}
        d2.download_button("Export JSON", to_json([s for s in ranked if s.company.name in keep], matches),
                           "signal_radar_companies.json", "application/json")

# ---------------- Drill-down ----------------
with tab_drill:
    if not ranked:
        st.info("No results yet. Run a scan first.")
    else:
        pick = st.selectbox("Company", [f"#{s.rank} {s.company.name} ({s.tier}, {s.score})" for s in ranked])
        s = ranked[int(pick.split()[0][1:]) - 1]
        c = s.company
        a, b, d = st.columns(3)
        a.metric("Tier", s.tier)
        b.metric("Score", s.score)
        d.metric("Signals", len(s.signals))
        st.write(f"**Domain:** {c.domain or 'unknown'}  ·  **Location:** {c.location or 'unknown'}  ·  "
                 f"**Employees:** {c.employees if c.employees is not None else 'unknown'}  ·  "
                 f"**Sources:** {', '.join(c.sources)}")
        st.markdown("#### Sales hand-off")
        st.write(f"**Likely buyer:** {s.persona}")
        st.info(s.outreach)
        st.markdown("#### Evidence (one row per signal found)")
        ev = [m for m in matches if m.company_id == c.company_id]
        ev.sort(key=lambda m: (-{"Very high": 5, "High": 4, "Medium-high": 3, "Conditional": 1, "Low": 0.5}[m.strength], -m.confidence))
        st.dataframe(pd.DataFrame([{
            "Signal": m.signal_name, "Strength": m.strength, "Match type": m.match_type.capitalize(),
            "Evidence quote": m.evidence_quote, "Source type": m.source_type.replace("_", " "),
            "Source URL": m.source_url, "Date posted": m.published_at, "Confidence": m.confidence,
            "Reason": m.reason, "Stockly alignment": ", ".join(m.stockly_alignment)} for m in ev]),
            hide_index=True, width="stretch",
            column_config={"Source URL": st.column_config.LinkColumn("Source URL", display_text="open")})
        st.markdown("#### How the score was calculated")
        st.code("\n".join(s.breakdown))
        st.markdown("#### ICP check")
        st.write(" · ".join(c.icp_reasons))
        if len(c.aliases) > 1:
            st.caption("Merged name variants: " + ", ".join(c.aliases))

# ---------------- Domain lookup ----------------
with tab_lookup:
    dom = st.text_input("Company domain", placeholder="acmemfg.com")
    if dom:
        r = pipeline.lookup_domain(dom)
        if not r["found"]:
            st.warning(r["message"])
        else:
            st.write(f"**{r['company']['name']}**: in ICP: {r['in_icp']} · tier: {r['tier'] or '-'} · score: {r['score'] or '-'}")
            if r["outreach"]:
                st.info(f"{r['persona']}: {r['outreach']}")
            st.dataframe(pd.DataFrame(r["signals"])[["signal_name", "strength", "match_type", "evidence_quote",
                                                    "source_url", "published_at", "confidence", "reason"]],
                         hide_index=True, width="stretch",
                         column_config={"source_url": st.column_config.LinkColumn(display_text="open")})

# ---------------- Run log ----------------
with tab_log:
    runs = pipeline.recent_runs(10)
    if not runs:
        st.info("No runs yet.")
    for r in runs:
        llm = r.get("llm", {})
        with st.expander(f"Run {r['run_id']}  ·  {len(r.get('errors', []))} errors  ·  "
                         f"LLM calls {llm.get('calls', 0)}  ·  ${llm.get('cost_usd', 0):.4f}"):
            src = pd.DataFrame(r.get("sources", {})).T.fillna(0)
            if not src.empty:
                st.markdown("**Sources hit**")
                st.dataframe(src, width="stretch")
            st.markdown("**Counters** (documents, matches, rejections)")
            st.json(r.get("counters", {}))
            st.markdown("**LLM tokens and cost**")
            st.json(llm)
            if r.get("errors"):
                st.markdown("**Errors**")
                st.dataframe(pd.DataFrame(r["errors"]), hide_index=True, width="stretch")
