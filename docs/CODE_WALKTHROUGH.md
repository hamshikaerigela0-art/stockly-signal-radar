# Code walkthrough (simple English)

Read this top to bottom. Each part explains the files of one stage, in the order the data flows.

- **Part 0**: the tools we used, and why (searching, cleaning, storing, pipeline, API, website)
- **Part 1**: Data Collection + Information Extraction (your steps 1 and 2)  <- this file, finished
- Part 2: Signal detection (your steps 3 to 6)  <- next
- Part 3: Company matching + ICP filter (your step 9)
- Part 4: Scoring + tiers (your steps 7 and 8)
- Part 5: Pipeline, API, dashboard (your step 10)

---

## Part 0. The tools we used, and why

### How the whole thing flows
```
public websites ──> connectors ──> Documents ──> detect signals ──> merge companies ──> score ──> output
 (Adzuna, SEC...)   (app/sources)   (.jsonl)     (app/detect)       (app/resolve)      (app/score)  (API + UI + CSV)
```
There is **no database**. Every stage reads one file and writes the next file in the `data/` folder. This makes it
easy to see and debug what each stage did: open the file and read it.

### What we used for each job
| Job | Tool | Why this one |
|---|---|---|
| **Searching public sources** | **httpx** (Python library) + the sources' own public APIs | httpx sends web requests (like a browser, but from code). We use official APIs (Adzuna, Greenhouse, Lever, SEC EDGAR), which is allowed and stable. We do **not** scrape web pages. |
| Reading HTML (job text) | **BeautifulSoup + lxml** | Job descriptions arrive as HTML (`<p>`, `<li>`...). BeautifulSoup removes the tags and leaves clean text. lxml is the fast engine under it. |
| Shape of the data | **pydantic** | Defines `Document`, `Match`, `Company`. If a field has the wrong type, it fails loudly instead of silently saving bad data. Also converts to/from JSON in one line. |
| Settings (no code changes) | **YAML files** in `config/` + **PyYAML** | Signals, weights, ICP rules, search phrases live in text files, so a sales person can edit them without touching Python. |
| Secrets (API keys) | **.env file + python-dotenv** | Keys stay out of the code and out of Git. |
| Storing data | **Plain files**: `.json.gz` (cache), `.jsonl` (one record per line), `.csv` | Simple, readable, no setup. |
| Finding signals | **Regex keywords + an LLM (Gemini, free tier) + a pattern rule** | Keywords are fast and exact. The LLM catches pain said in other words. The pattern rule counts repeated planner jobs. |
| Building the pipeline | **Plain Python functions** in `app/pipeline.py`, called in order | No Airflow or other framework: our pipeline is 4 stages, so a framework would add complexity and no value. |
| Backend (programs call it) | **FastAPI + uvicorn** | FastAPI makes the API endpoints (start scan, list companies, export). uvicorn is the server that runs it. |
| Website / dashboard | **Streamlit** (+ **pandas** for tables) | Streamlit turns a Python script into a web page: tables, filters, buttons, with no HTML/JavaScript. Pandas shapes the data into the tables you see. |
| Export | Python's built-in **csv** and **json** | No extra library needed. |

### "Hosting" the website
Streamlit runs a small web server on your own computer (`streamlit run ui/app.py` -> http://localhost:8501).
We did **not** deploy it to the internet. For the demo you run it locally and record the screen.

---

## Part 1. Data Collection + Information Extraction

The order of the files, as data flows through them:

1. `config/sources.yaml` - what to search
2. `app/models.py` - the shape of one result (`Document`)
3. `app/utils/text.py` - HTML cleaning helpers
4. `app/runlog.py` - the run diary
5. `app/sources/base.py` - shared engine (cache, retries, polite delay)
6. `app/sources/adzuna.py`, `greenhouse.py`, `lever.py`, `sec_edgar.py` - the four connectors
7. `app/sources/__init__.py` - the registry that creates the connectors
8. `scripts/fetch.py` - the command that runs it all

---

### 1.1 `config/sources.yaml` (settings, no code)

```yaml
cache_dir: data/cache
```
Folder where raw answers are saved so a run can be repeated without calling the internet again.

```yaml
http:
  timeout_seconds: 30     # give up on one request after 30 seconds
  max_retries: 3          # try again up to 3 times if the server is busy
  backoff_seconds: 2      # wait 2s, then 4s, then 8s between tries
```

```yaml
title_filter: &title_filter
  - planner
  - buyer
  ...
```
Job titles worth keeping. Stockly sells to planning and supply-chain teams, so a "Marketing Manager" job is noise.
`&title_filter` gives the list a name so Greenhouse and Lever can reuse it with `*title_filter` (write once, use twice).

```yaml
sources:
  adzuna:  enabled, country: us, results_per_page: 50, max_pages: 1, max_days_old: 60, queries: [...]
```
- `queries`: the 11 phrases we search ("material planner", "expeditor", "kanban"...).
- `max_pages: 1`: only the first page per phrase, because the free Adzuna plan allows only 25 calls in total.
- `max_days_old: 60`: only jobs posted in the last 60 days (fresh evidence).

```yaml
  greenhouse / lever:  boards: - {token: stratolaunch, company: "Stratolaunch", domain: stratolaunch.com}
```
A "board" is one company's career page. `token` is the name in its web address, `company` is the display name,
`domain` is its website (the only place we get a real domain from).

```yaml
  sec_edgar: forms: ["10-K","10-Q"], lookback_days: 365, sic_range: [2000, 3999], queries: [...], passage_terms: [...]
```
- `forms`: annual (10-K) and quarterly (10-Q) reports.
- `sic_range 2000-3999`: the government's industry codes for manufacturing.
- `queries`: exact phrases to search inside filings ("material shortages"...).
- `passage_terms`: filings are 100+ pages, so we only keep paragraphs containing these words.

---

### 1.2 `app/models.py` (the common shape)

```python
class Document(BaseModel):
    doc_id: str          # unique id like "adzuna:5984057191"
    source: str          # adzuna | greenhouse | lever | sec_edgar
    source_type: str     # job_posting | sec_filing   (this is how we know we have a non-job source)
    company_name: str    # as written in the source (cleaned up later in Step 3)
    company_domain: str | None = None
    title: str
    url: str             # link a salesperson can click to check the evidence
    published_at: str | None = None   # YYYY-MM-DD
    location: str | None = None
    country: str | None = None
    text: str            # clean text. Every evidence quote must be found in here.
    extra: dict = Field(default_factory=dict)   # source-specific bonus facts
```
- **Why it exists**: Adzuna, Lever and SEC send completely different JSON. Converting each into one `Document` means
  all later steps work the same, whatever the source.
- `str | None = None` means "this field may be empty".
- `extra` holds things only one source has (SEC: CIK, SIC codes; Adzuna: category).
- `Match` and `Company` (same file) are used in later steps and explained in Parts 2 and 3.

---

### 1.3 `app/utils/text.py` (cleaning helpers)

```python
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
```
SEC filings are XML-style pages; BeautifulSoup warns when it reads them as HTML. It works fine, so we hide the warning.

```python
try:
    import lxml
    _PARSER = "lxml"
except ImportError:
    _PARSER = "html.parser"
```
Use the fast parser (lxml) if installed, otherwise Python's built-in one. The program works either way.

**`html_to_text(raw)`**
1. `if not raw: return ""` - empty input gives empty text, no crash.
2. `html.unescape(raw)` - Greenhouse sends HTML that is itself escaped (`&lt;p&gt;`). Unescape first so tags become real tags.
3. `BeautifulSoup(raw, _PARSER)` - read the HTML.
4. `for tag in soup(["script","style"]): tag.decompose()` - delete JavaScript/CSS, which is not job text.
5. `soup.get_text("\n")` - take the visible text, one block per line.
6. `re.sub(r"[ \t ]+", " ", line).strip()` - collapse extra spaces (including non-breaking spaces).
7. Drop empty lines and join with `\n`.

**`html_to_line(raw)`** - same idea but returns one single line. Used for titles like `<strong>Material</strong> Planner`.

**`extract_passages(text, terms, max_passages, min_len=80)`** - for long SEC filings:
- go through the text paragraph by paragraph,
- skip paragraphs shorter than 80 characters (headings, page numbers) or already seen,
- keep a paragraph only if it contains one of our terms,
- stop at `max_passages` (40).

This turns a 100-page filing into a handful of relevant paragraphs.

---

### 1.4 `app/runlog.py` (the run diary)

`RunLog` is an object passed to every connector. It records what happened so the dashboard's "Run log" can show it.
- `__init__`: makes a `run_id` from the time (`20261205-170822`), and empty counters.
- `add(source, key)`: count something for one source (`requests`, `cache_hits`, `retries`, `docs`).
- `count(key)`: count something for the whole run (`documents_total`).
- `error(source, message)`: store an error with its time, and bump that source's error count.
- `save()`: write everything to `data/runs/<run_id>.json`.
- `summary()`: the table printed in the terminal.
- `self.llm`: token and cost counters, filled later by the LLM step.

Why: the task asks for a run log with errors, retries and cost. A failed call is recorded, never hidden.

---

### 1.5 `app/sources/base.py` (the shared engine)

All four connectors inherit this class, so caching, retries and politeness are written **once**.

**Imports and constants**
- `gzip`: compress cache files (smaller on disk). `hashlib`: turn a URL into a short fixed file name.
- `httpx`: sends the web requests. `time`: waiting.
- `SECRET_PARAMS = {"app_id","app_key","api_key","key","token"}`: parameters that are **never** saved or used in the cache name.

**`class SourceError`** - our own error type: "this request failed for good".

**`class BaseSource`**
```python
name = "base"; source_type = "job_posting"; min_interval = 0.5
```
Defaults each connector overrides. `min_interval` = minimum seconds between live requests (be polite to the server).

**`__init__`**
- stores settings and the run log,
- reads timeout/retry settings from the `http:` block of the YAML,
- creates `data/cache/<name>/` (e.g. `data/cache/adzuna/`),
- opens one `httpx.Client` with `follow_redirects=True` and a `User-Agent` that names our app (servers like to know who calls).

**`fetch()`** - empty on purpose (`raise NotImplementedError`): every connector must write its own.

**`title_ok(title)`** - returns True if the job title contains any word from `title_filter` (or if no filter is set).

**`get_json` / `get_text`** - the two "download" functions every connector uses.
`get_text` logic:
1. Work out the cache file for this URL + parameters.
2. If it exists and caching is on: count a `cache_hit`, read it from disk, return. **No internet call, no Adzuna quota used.**
3. Otherwise call `_live_get(...)` for the real answer.
4. Save `{url, params, fetched_at, body}` to the cache file (gzip JSON) and return the body.

`get_json` = `get_text` + `json.loads`.

**`_cache_path`** - removes secret parameters, sorts the rest (so order does not matter), hashes `url + params` with SHA-1,
and returns `data/cache/<source>/<hash>.json.gz`. Because keys are removed first, your API key is **never written to disk**.

**`_live_get`** - the real request, with retries:
```python
for attempt in range(self.max_retries + 1):      # 4 tries in total
    wait for min_interval since the last request   # polite pause
    runlog.add("requests"); if attempt: runlog.add("retries")
    try:   r = client.get(...)
    except httpx.HTTPError:  last_err = <error name>        # network problem -> retry
    else:
        200            -> return the text
        404, 403, ...  -> raise SourceError   (retrying cannot help)
        429, 5xx       -> remember and retry  (server busy / rate limited)
    sleep backoff * 2**attempt                  # 2s, 4s, 8s: wait longer each time
raise SourceError("gave up after N retries")
```
This is exactly the "retries with backoff" and "errors logged" the task asks for.

---

### 1.6 The four connectors (`app/sources/`)

Every connector has the same pattern: **loop over what to search -> call `get_json` -> pick fields out -> build `Document`s -> log the count**.
Each failure is caught (`except SourceError`), written to the run log, and the run continues.

#### `adzuna.py` - job source #1 (needs a key)
1. `API = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"` - Adzuna's official search address.
2. `fetch()` reads `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` from `.env`. Missing -> log an error and return nothing (no crash).
3. For each phrase in `queries`, for each page (1 only): build `params`:
   `what_phrase` (exact phrase), `results_per_page` (50), `max_days_old` (60). If `where` is set, add the region (used by "scan by region").
4. `self.get_json(...)` - cache first, internet second. On `SourceError`: log it and `break` (skip the rest of this phrase).
5. For each job `r` in `results`:
   - `job_id` = Adzuna's id; `if job_id in seen: continue` - the same job shows up under several phrases; keep it once.
   - Build the `Document` (this is the **information extraction**):
     `company_name` <- `company.display_name`, `title` <- `html_to_line(title)`, `url` <- `redirect_url`,
     `published_at` <- first 10 characters of `created` (YYYY-MM-DD), `location` <- `location.display_name`,
     `text` <- `html_to_text(description)`, `extra.category`, and `description_truncated: True`.
6. `if len(results) < per_page: break` - fewer results than a full page means no more pages.
7. `runlog.add("docs", len(docs))` and return.

Why `description_truncated`: Adzuna gives only a ~500 character snippet, and the later steps need to know the text is partial.

#### `greenhouse.py` - job source #2 (no key)
1. Public address: `https://boards-api.greenhouse.io/v1/boards/<token>`.
2. For each board in the YAML: call the board info (for the company name) and `/jobs?content=true` (all jobs **with full descriptions**).
3. `company = board.company or info.name or token` - use the name we configured, else Greenhouse's, else the token.
4. For each job: `if not title_ok(title): count "greenhouse_skipped_title"; continue` - keep only planning/buying roles.
5. Build the `Document`: date from `first_published` (or `updated_at`), location from `location.name`,
   full text from `content`, and `company_domain` from the board config.
6. Full text is why Greenhouse and Lever give the best evidence quotes.

#### `lever.py` - job source #3 (no key)
Same idea, with two differences:
- A Lever posting is split into parts, so the code joins `descriptionPlain`, every bullet list (`lists`: duties and requirements),
  and the closing `additional` note into one text.
- The date is `createdAt` in **milliseconds**: `datetime.fromtimestamp(created / 1000, ...)` converts it to YYYY-MM-DD.

#### `sec_edgar.py` - the non-job source (no key, but an email is required)
SEC rule: every request must carry a `User-Agent` with your email, and stay under 10 requests per second.
`min_interval = 0.15` keeps us under that. If `SEC_USER_AGENT` has no `@`, the connector logs an error and stops.

`clean_company_name`: EDGAR names look like `ACME CORP (ACME) (CIK 0000123456)`; the regex `\s*\(.*?\)` removes the brackets.

`fetch()` works in two phases:

**Phase 1: search** (find which filings mention our phrases)
- Calls `https://efts.sec.gov/LATEST/search-index` for each phrase, limited to 10-K/10-Q and the last 365 days.
- Keeps a `filings` dictionary keyed by `(adsh, filename)` so a filing found by two phrases counts once
  (and remembers which phrases found it in `queries`).
- Skips exhibits (`file_type` not in forms) and non-manufacturers (SIC code outside 2000-3999 -> count `sec_skipped_non_manufacturing_sic`).
- Stops at `max_hits_per_query` (15) and `max_filings` (60), to keep the volume small.

**Phase 2: download and shrink**
- Build the filing URL from `cik`, `adsh` and `filename` (`ARCHIVE` template).
- `get_text(url)` downloads the full filing (cached, so the full raw filing is always kept on disk).
- `extract_passages(html_to_text(raw), terms, 40)` keeps only paragraphs with our terms.
  No relevant paragraph -> count `sec_no_relevant_passages` and skip.
- Build the `Document`: title `"10-K filed 2025-12-17"`, date `file_date`, location `biz_locations[0]`,
  `extra` with `cik`, `form`, `sics`, `biz_states`, `matched_queries`. Those `sics` and `biz_states` are used later by the ICP filter.

---

### 1.7 `app/sources/__init__.py` (the registry)

```python
SOURCES = {"adzuna": AdzunaSource, "greenhouse": GreenhouseSource, "lever": LeverSource, "sec_edgar": SecEdgarSource}
```
A name -> class dictionary. **To add a source**: write a new class, add one line here, add a block in `sources.yaml`.

`build_sources(cfg, runlog, use_cache, only)`:
- loop over the `sources:` block of the YAML,
- skip a source if `only` excludes it or `enabled: false`,
- if the name is not in `SOURCES`, log an error,
- otherwise create the connector, passing its settings, the run log, the `http:` settings, the cache folder and `use_cache`.

---

### 1.8 `scripts/fetch.py` (the start button for Step 1)

1. `load_dotenv()` - load the keys from `.env` into the program.
2. Read `config/sources.yaml`, make a `RunLog`.
3. `--only adzuna` runs one source; `--refresh` ignores the cache (**never use it for Adzuna**).
4. `for source in build_sources(...)`: `docs.extend(source.fetch())`. Wrapped in `try/except`, so **one broken source does not stop the others**.
5. Write each document as one JSON line to `data/docs/<run_id>.jsonl` and to `data/docs/latest.jsonl`
   (`d.model_dump_json()` is pydantic turning a `Document` into JSON).
6. Save the run log, then print the summary table, documents per source, unique companies, and 3 sample documents.

**Result of Part 1**: `data/docs/latest.jsonl` (568 documents) and the raw answers in `data/cache/`.

---

Next: Part 2 (signal detection: keywords, LLM, patterns, confidence, "no quote, no signal").
