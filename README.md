# Stockly Signal Radar

Finds US manufacturing companies that show **buying signals for Stockly** (an AI inventory and supply-planning
layer on top of a company's ERP), using only public sources. It returns a ranked list. Every match has the signal,
an **exact quote** from the source, and a **link** to check it.

Take-home task for Analytos Labs (GTM Engineer).

- Sample run: 568 documents -> 47 companies (4 Hot, 4 Warm, 39 Watch). 39 of them have a Very high or High signal.
- Sample export: [`data/exports/companies.csv`](data/exports/companies.csv) (companies) and
  [`data/exports/evidence.csv`](data/exports/evidence.csv) (one row per quote).
- Evaluation: [`eval/EVALUATION.md`](eval/EVALUATION.md). Code walkthrough: [`docs/CODE_WALKTHROUGH.md`](docs/CODE_WALKTHROUGH.md).

> The sample run is a **snapshot** (data fetched on 2026-12-05 and kept in the cache). It is real data, not live.

---

## 1. Quick start (Windows PowerShell, Python 3.13)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # then fill in the keys (see below)
```

`.env` keys:

| Key | Needed for |
|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Adzuna job search (free key from developer.adzuna.com) |
| `SEC_USER_AGENT` | SEC EDGAR. Must look like `AppName your-email@example.com` (SEC rule) |
| `LLM_PROVIDER`, `GEMINI_API_KEY` (or `GROQ_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) | Indirect signals (LLM pass). Optional: `--no-llm` works without it |

Run the pipeline:

```powershell
python -m scripts.run                   # whole pipeline: fetch -> detect -> resolve -> score -> export (uses cache)
python -m scripts.run --no-llm          # same, without the LLM pass (free)
python -m scripts.run --query "material planner" --region Ohio   # custom search (1 Adzuna call)
python -m scripts.run --companies "Acme Manufacturing,acme.com"  # keep only these companies (names or domains)
# or one stage at a time (each reads the previous stage's file):
python -m scripts.fetch                 # data/docs/latest.jsonl
python -m scripts.detect --no-llm       # data/matches/latest.jsonl   (drop --no-llm to use the LLM)
python -m scripts.resolve               # data/resolved/*.jsonl
python -m scripts.score                 # data/scored/companies.jsonl
```

Start the API and the UI:

```powershell
uvicorn app.api.main:app --reload       # http://127.0.0.1:8000/docs
streamlit run ui/app.py                 # http://localhost:8501
```

> **Adzuna free plan = 25 API calls in total.** Reruns use the cache and make no calls.
> Never run `scripts.fetch --refresh` for Adzuna.

---

## 2. Architecture (source -> extract -> resolve -> score -> output)

```
 public sources        extract            detect signals         resolve              score               output
 ┌────────────┐     ┌──────────┐     ┌───────────────────┐   ┌────────────────┐   ┌──────────────┐   ┌───────────────┐
 │ Adzuna     │     │          │     │ keyword  (direct) │   │ merge names    │   │ strength     │   │ FastAPI       │
 │ Greenhouse │ --> │ Document │ --> │ LLM    (indirect) │-->│ staffing firms │-->│  x confidence│-->│ Streamlit UI  │
 │ Lever      │     │ (.jsonl) │     │ pattern           │   │ domain + ICP   │   │  x recency   │   │ CSV / JSON    │
 │ SEC EDGAR  │     │          │     │ "no quote,        │   │                │   │ tiers        │   │ sales hand-off│
 └────────────┘     └──────────┘     │  no signal" check │   └────────────────┘   └──────────────┘   └───────────────┘
   app/sources        app/models      app/detect            app/resolve             app/score            app/api, ui, output
```

There is no database. Each stage reads one file from `data/` and writes the next one, so you can open any file and see
what a stage did. `app/pipeline.py` chains the stages; the CLI, the API and the UI all call it, so they give the same result.

| Folder / file | What it does |
|---|---|
| `config/*.yaml` | All settings: sources, signals, detection, ICP, scoring, hand-off text. Edit these, not the code |
| `app/sources/` | One connector per source. All extend `BaseSource` (cache, retries, polite delay) |
| `app/models.py` | `Document`, `Match`, `Company`: the shape of the data between stages |
| `app/detect/` | Keyword, LLM and pattern detection, plus the quote check |
| `app/resolve/` | Name merging, staffing-agency handling, domain finding, ICP filter |
| `app/score/scorer.py` | Score, breakdown and tier |
| `app/output/` | CSV/JSON export and the sales hand-off (persona + outreach line) |
| `app/api/main.py` | FastAPI: start a scan, list companies, company signals, export |
| `ui/app.py` | Streamlit: run panel, ranked list with filters, drill-down, lookup, run log |
| `scripts/` | Command-line runners (one per stage, and `run.py` for all) |
| `eval/` | Labeled documents, evaluation reports |

Raw responses are cached as `.json.gz` in `data/cache/<source>/` (API keys are never stored in the cache).

### What each source gives

| Source | Type | Text we get |
|---|---|---|
| Adzuna | job postings | Only a short snippet (~500 characters) |
| Greenhouse | job postings | Full description |
| Lever | job postings | Full description |
| SEC EDGAR | 10-K / 10-Q filings (non-job source) | Only the paragraphs that mention our terms (the full filing stays in the cache) |

### Signal detection

Each match has: `signal_id`, `match_type` (direct or indirect), exact `evidence_quote`, `confidence` (0-1), a one-line `reason`,
and the `detector` (keyword, llm, pattern).

- **Keyword pass (direct):** regex patterns per signal, checked sentence by sentence. Skips HR boilerplate, and on SEC filings it
  skips "could / may / might" risk wording unless the sentence says it already happened.
- **LLM pass (indirect):** the model reads the document and the signal list, and returns matches in JSON. Answers are cached.
- **Pattern pass:** "difficulty hiring planners" is detected from the pattern of postings: 3+ planner roles open at once for one company,
  or one planner role open 90+ days.
- **No quote, no signal:** any match whose quote is not word-for-word in the source text is dropped. This is checked in code for every
  match, so the LLM cannot invent evidence.
- **Confidence:** a keyword hit gets the fixed confidence set for that signal in `signals.yaml` (0.7 to 0.9). An LLM match gets the
  model's own confidence and is dropped below 0.6.

### Company resolution

- Names are cleaned and merged ("ACME Mfg. Inc." and "Acme Manufacturing" become one company).
- **Staffing agencies** (list in `config/icp.yaml`) are dropped, or resolved to the employer named in the posting.
- A domain is captured when it appears in the company's own text, or from `config/firmographics.yaml` (manual facts).
- **ICP filter** (configurable in `config/icp.yaml`): US, manufacturing (SEC SIC 2000-3999, Adzuna manufacturing category, factory words in
  the text), 50 to 5,000 employees. Headcount comes from 10-K text when available. **Unknown size is kept but flagged.**
  Every decision stores its reasons (`icp_notes`).

---

## 3. How to add a source

1. Create `app/sources/<name>.py` with a class that extends `BaseSource`, sets `name` and `source_type`, and implements `fetch()`
   returning a list of `Document`. Use `self.get_json(...)` / `self.get_text(...)` so you get caching, retries and logging for free.
2. Add the class to `SOURCES` in `app/sources/__init__.py`.
3. Add a block for it under `sources:` in `config/sources.yaml`.

Look at `app/sources/lever.py` (about 60 lines) as the smallest example.

## 4. How to add or edit a signal

Everything is in `config/signals.yaml`. No code change is needed. Add a block like this:

```yaml
  - id: my_new_signal
    name: Human-readable name
    strength: High                  # Very high | High | Medium-high | Conditional | Low
    stockly_alignment: [Shortage Alerts]
    meaning: What the pain is (this sentence is sent to the LLM)
    direct_keywords:                # regex, case-insensitive. A hit = DIRECT match
      - '\bmy phrase\b'
    direct_confidence: 0.8
    exclude_context: [word]         # optional: ignore a hit if the same sentence has one of these
    exclude_doc_context: [word]     # optional: ignore a hit if the whole document has one of these
    indirect_examples:              # optional: the same pain said in other words (sent to the LLM)
      - "example sentence"
```

To change the sales hand-off for a signal, edit `config/handoff.yaml`. Then run `python -m scripts.detect` again.

## 5. Scoring logic

All numbers are in `config/scoring.yaml`. For each company:

1. **Per signal:** `strength weight x confidence x recency`
   - Weights: Very high 5, High 4, Medium-high 3, Conditional 1, Low 0.5.
   - Recency: the evidence loses half its value every **90 days** (undated evidence counts half).
2. **Repeat bonus:** the same signal in more documents adds 5% per extra document, at most 15%.
3. **Source diversity:** the same signal confirmed by different source types (a job posting and a 10-K) is multiplied by **1.25**.
4. **Breadth:** each additional different signal adds 15%, at most 60%. Several different signals beat one signal repeated.
5. **Tiers:**
   - **Hot:** score >= 8 **and** at least one Very high / High signal with confidence >= 0.7.
   - **Warm:** score >= 4 and at least one Very high / High signal with confidence >= 0.6.
   - **Watch:** everything else in the ICP.
   - A company with only Conditional or Low signals can **never** be Hot (or Warm).

Every score has a line-by-line breakdown, shown in the UI drill-down and in `GET /companies/{id}/signals`.

## 6. API and run modes

| Endpoint | What it does |
|---|---|
| `POST /scans` | Start a scan in the background. Body: `query`, `region`, `companies` (names or domains), `use_llm` |
| `GET /scans/{id}` | Status and run log of a scan |
| `GET /companies?tier=&signal=&source=` | Ranked list with filters |
| `GET /companies/{id_or_domain}/signals` | One company: evidence, score breakdown, persona and outreach line |
| `GET /lookup?domain=acme.com` | Single-company lookup by domain |
| `GET /export?format=csv\|json` | Download the ranked list |
| `GET /runs` | Recent run logs |

Run modes: on-demand scan (default sources, or a custom query and/or region, or a company list) and single-company lookup by domain.
A custom Adzuna query costs 1 API call (cached afterwards).

## 7. Cost per 100 documents

Only the **LLM pass** costs money. Keyword detection, pattern detection, resolution and scoring cost nothing.

Measured on the real run (Gemini free tier, `gemini-3.5-flash-lite`): **198 LLM calls, 283,155 input tokens, 4,656 output tokens**, which is
about **1,430 input tokens and 24 output tokens per document**. About 87 of every 100 documents contain a trigger word and go to the LLM.

| Provider (prices from `config/detection.yaml`, marked "check current price") | Estimated cost per 100 documents sent to the LLM |
|---|---|
| Gemini free tier | **$0** (but about 7 seconds per call, so about 12 minutes per 100 documents) |
| OpenAI `gpt-4o-mini` ($0.15 in / $0.60 out per million tokens) | about $0.02 |
| Anthropic `claude-haiku-5-5` ($1 in / $5 out per million tokens) | about $0.16 |

The arithmetic: 100 documents x 1,430 input tokens = 143,000 input tokens and 2,400 output tokens. A cost cap (`max_docs: 200`) limits
the documents sent to the LLM per run. Cached answers cost nothing on a rerun. The run log in the UI shows tokens and cost for every run.

## 8. Limitations

Measured on 46 hand-labeled documents (details in [`eval/EVALUATION.md`](eval/EVALUATION.md)):
**direct matches: precision 0.60, recall 0.82. Indirect matches: precision 0, recall 0** (6 labeled cases, none found).
The set is small, labeled by one person, and was tuned on after seeing its errors, so the numbers are indicative only.

- **Indirect detection is weak.** Adzuna gives only ~500 characters per job, the LLM sees only 200 of 496 candidate documents (cost cap), and the
  prompt favors precision. Fixes to try: full descriptions for the best candidates, a higher cap, and an LLM that judges the keyword hit.
- **Keyword false positives remain.** "Expeditor" jobs that are not purchasing, and finance wording such as "inventory reduction impacts".
- **Company size is mostly unknown** (42 of 47 companies) because free sources rarely give headcount. These companies are kept and flagged.
- **Few domains** (2 of 47). They are found only when they appear in the text; more can be added in `config/firmographics.yaml`.
- **Coverage is limited:** 11 Adzuna search phrases (1 page each), 3 company boards, 60 filings. This is a sample, not all US manufacturers.
- **Manufacturing status** can rest on weak evidence for some companies (for example a factory word in one job text).
- **Not live.** A fresh pull needs new API calls; Adzuna's free plan allows very few.

## 9. Terms of use: how each source is handled

| Source | How we use it |
|---|---|
| **Adzuna** | Official API with our own free key. We use the data as returned (a short snippet) and keep the link back to Adzuna (`redirect_url`). We stay inside the free-plan limit (25 calls), and cache every answer so we do not call again. No web scraping |
| **Greenhouse** | The public Job Board API, which is designed for public job listings. No login, no scraping of web pages. Only the boards we list in the config |
| **Lever** | The public Postings API. Same approach as Greenhouse |
| **SEC EDGAR** | Public data. We follow SEC's fair-access rules: a `User-Agent` that identifies us with a contact email, and fewer than 10 requests per second (one request every 0.15 seconds at most) |

General rules we follow: official APIs only, a polite minimum gap between requests, retries with backoff (no hammering a server that says "busy"),
caching so repeated runs do not call the sources again, and API keys kept in `.env` (never in the code, the cache or the repo).
Evidence is limited to a short quote plus a link to the original page. We do not republish whole job postings or filings.
LLM calls send only the text of public postings and filings.
