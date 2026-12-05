# Project context for Claude

## What this is
Take-home task "Stockly Signal Radar – GTM Engineer Task" for Analytos Labs.
Build a tool that finds US manufacturing companies showing buying signals for Stockly
(AI inventory and supply-planning layer on top of a company's ERP), from public sources,
and returns a ranked list with signal, exact evidence quote and source URL per match.
Follow the problem statement exactly. Do not add features beyond it.

## How to work with the user
- The user is new to coding. Use simple English and explain each step.
- Give one step at a time. Ask the user to run commands and share the output.
- Windows + PowerShell. Python 3.13 in `.venv` (activate: `.venv\Scripts\activate`).
- Always read/write files with `encoding="utf-8"` (Windows cp1252 crashed us once).

## The 7 steps (one per capability in the task)
1. Source connectors (2+ job sources, 1 non-job source, cache)  <- ~80% done
2. Signal detection: keyword pass (direct) + LLM (indirect), signals in `config/signals.yaml`,
   every match = signal_id, match_type, exact quote, confidence 0-1, one-line reason.
   "No quote, no signal": drop any match whose quote is not word-for-word in the source text.
   Pattern signal: same planner job reposted 90+ days or several planner roles open at once.
3. Company resolution (merge "ACME Mfg. Inc." = "Acme Manufacturing", capture domain),
   merge evidence across sources, ICP filter (config: NAICS 31-33, US, 50-5,000 employees),
   staffing agencies: drop or resolve to the named employer.
4. Scoring: strength weight (Very high 5, High 4, Med-high 3, Conditional 1, Low 0.5)
   x confidence x recency decay; breadth (distinct signals) and source diversity bonus;
   Conditional/Low alone can never be Hot; explainable breakdown; tiers Hot/Warm/Watch.
5. Output: FastAPI (start scan, list companies, company signals, export) + Streamlit UI
   (run panel, ranked list with tier/signal/source filters, drill-down, run log with
   errors/retries/LLM tokens/cost) + CSV/JSON export + sales hand-off (persona + outreach line).
6. Run modes: on-demand scan (query/region/company list), single-company lookup by domain.
7. Evaluation: 40+ hand-labeled docs (10+ negatives), precision/recall for direct and
   indirect separately, 3 failure cases explained.
Deliverables also: real sample run with 25+ US manufacturing companies having a Very high or
High signal, exported CSV committed, README (architecture, add a source, add a signal,
scoring, cost per 100 docs, limitations and terms of use), demo video.

## Current state
- Step 1 DONE: 568 docs (Adzuna 491, SEC EDGAR 60, Greenhouse/Lever 17), 0 errors.
  Boards in config: stratolaunch, momsmeals (greenhouse), acronaviation (lever).
- Adzuna is on the free plan: only 25 calls total, 11 used. `max_pages: 1`.
  NEVER run Adzuna with `--refresh`; reruns must use the cache.
- Step 2 code added: `config/signals.yaml` (15 signals), `config/detection.yaml` (LLM + cost),
  `app/detect/` (signals, text_units, keyword, llm, patterns, pipeline), `scripts/detect.py`.
  Run: `python -m scripts.detect --no-llm` (free) or `python -m scripts.detect` (needs LLM key in .env).
  Output: `data/matches/latest.jsonl`. LLM answers cached in `data/cache/llm/`.
- Step 2 LLM: free Gemini (model name in `config/detection.yaml`, now gemini-3.5-flash-lite) via
  LLM_PROVIDER=gemini + GEMINI_API_KEY in .env; groq also supported. 7 s gap between calls (free tier).
  Max 200 docs per run.
- Step 2 false-positive guards (config only): `exclude_doc_context` per signal (whole-document exclusion),
  `hypothetical_markers` / `realized_markers` in detection.yaml (SEC "could/may" risk wording is not real pain).
- Step 3 code added: `config/icp.yaml` (ICP, staffing, name rules), `config/firmographics.yaml` (manual facts),
  `app/resolve/` (names, staffing, domains, icp, resolver), `scripts/resolve.py`.
  Run: `python -m scripts.resolve` -> `data/resolved/companies.jsonl` + `data/resolved/matches.jsonl`.
  Company size: from 10-K text when available, else unknown (kept but flagged).
- Step 4 code added: `config/scoring.yaml` (weights, 90-day half-life, breadth, diversity, tiers),
  `app/score/scorer.py`, `scripts/score.py`. Run: `python -m scripts.score` -> `data/scored/companies.jsonl`.
  Hot needs score >= 8 AND a Very high/High signal with confidence >= 0.7.
- Run order: fetch -> detect -> resolve -> score.
- Steps 5-6 code added: `app/pipeline.py` (scan + lookup, used by API/UI/CLI), `app/output/` (handoff, export),
  `config/handoff.yaml` (persona + pitch per signal), `app/api/main.py` (FastAPI), `ui/app.py` (Streamlit),
  `scripts/run.py` (whole pipeline). Exports in `data/exports/` (companies.csv, evidence.csv, companies.json).
  Start API: `uvicorn app.api.main:app --reload`. Start UI: `streamlit run ui/app.py`.
- DONE: real full run (568 docs -> 47 companies: Hot 4, Warm 4, Watch 39; 39 with a Very high/High signal).
- DONE: Step 7 evaluation in `eval/` (46 labeled docs, 36 negatives; direct P 0.60 / R 0.82; indirect 0 / 0;
  report in `eval/EVALUATION.md`), `README.md`, `docs/CODE_WALKTHROUGH.md` (Parts 0-1 written; Parts 2-5 pending).
- Git: repo committed locally (`data/exports/` is un-ignored on purpose). Remote origin is on GitHub;
  the push needs the user to sign in (Claude cannot). git is at `C:\Program Files\Git\cmd\git.exe` (not on PATH).
- Next: push to GitHub, optional domains/headcounts in `config/firmographics.yaml` (only 2 of 47 have a domain,
  42 have unknown size), demo video, email to Analytos with Drive links.
