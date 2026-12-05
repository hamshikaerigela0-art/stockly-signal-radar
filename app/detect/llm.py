"""LLM classifier: finds INDIRECT mentions (the signal is implied by the work described).

- Works with Gemini or Groq (free tiers), Anthropic or OpenAI (plain HTTPS calls, no extra SDK).
- Every answer is cached in data/cache/llm/, so a rerun costs nothing and is reproducible.
- Tokens and cost are written to the run log.
- The model's quotes are NOT trusted: text_units.quote_in_source checks each one against the source.
"""

import gzip
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import httpx

from app.detect.signals import Signal
from app.detect.text_units import sentences
from app.models import Document
from app.runlog import RunLog

SYSTEM_PROMPT = """You are Signal Radar, a GTM analyst for manufacturing.
- You look for business pain, not technology buzzwords.
- You never report a signal without a word-for-word quote from the source.
- You say whether each signal is stated or inferred.
- You favor precision over recall, because a false Hot lead wastes a rep's time.
- You always return structured output."""

TASK_PROMPT = """Find Stockly buying signals in the document below.

SIGNALS (id: meaning | examples of indirect wording):
{signals}

RULES
1. Only report a signal when the WORK DESCRIBED shows the pain. Generic duties
   ("manage inventory", "work with suppliers", "use ERP") are NOT signals on their own.
2. Ignore company boilerplate: mission, culture, benefits, EEO text.
3. "quote" must be copied EXACTLY from ONE numbered line (same words, same order).
   You may copy a part of the line. Do not fix spelling, do not join lines.
4. match_type: "direct" if the line names the signal itself, "indirect" if it is implied.
5. confidence 0-1: 0.9 = clear and specific; 0.7 = likely; below 0.6 = do not report.
6. reason: one short line explaining why the quote shows this pain.
7. If nothing qualifies, return an empty list.

Return ONLY JSON in this shape:
{{"matches": [{{"signal_id": "...", "match_type": "indirect", "quote": "...", "confidence": 0.8, "reason": "..."}}]}}

DOCUMENT
Company: {company}
Title: {title}
Source: {source_type}
Lines:
{lines}"""


class LLMClient:
    """One client for all providers. Anthropic has its own format; Gemini, Groq and
    OpenAI all accept the OpenAI chat format at their own base_url."""

    def __init__(self, cfg: dict, runlog: RunLog, cache_dir: str = "data/cache/llm"):
        self.cfg = cfg
        self.runlog = runlog
        self.provider = os.getenv("LLM_PROVIDER") or cfg.get("provider", "gemini")
        if self.provider not in cfg["providers"]:
            raise ValueError(f"unknown LLM provider '{self.provider}' (see config/detection.yaml)")
        self.p = cfg["providers"][self.provider]
        self.model = self.p["model"]
        self.price = self.p["price_per_million"]
        self.key = os.getenv(self.p["key_env"])
        self.workers = self.p.get("workers", 1)
        self.min_gap = self.p.get("min_seconds_between_calls", 0)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(timeout=90)
        self.lock = threading.Lock()
        self._last_call = 0.0

    @property
    def ready(self) -> bool:
        return bool(self.key)

    def complete(self, prompt: str) -> str:
        key = hashlib.sha1(f"{self.provider}|{self.model}|{SYSTEM_PROMPT}|{prompt}".encode()).hexdigest()
        path = self.cache_dir / f"{key}.json.gz"
        if path.exists():
            with self.lock:
                self.runlog.llm["cache_hits"] = self.runlog.llm.get("cache_hits", 0) + 1
            with gzip.open(path, "rt", encoding="utf-8") as f:
                return json.load(f)["text"]

        text, tin, tout = self._call(prompt)
        cost = tin / 1e6 * self.price["input"] + tout / 1e6 * self.price["output"]
        with self.lock:
            self.runlog.llm["provider"] = f"{self.provider}/{self.model}"
            self.runlog.llm["calls"] += 1
            self.runlog.llm["input_tokens"] += tin
            self.runlog.llm["output_tokens"] += tout
            self.runlog.llm["cost_usd"] = round(self.runlog.llm["cost_usd"] + cost, 6)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump({"model": self.model, "text": text, "input_tokens": tin, "output_tokens": tout}, f)
        return text

    def _wait_turn(self) -> None:
        """Free tiers allow only a few calls per minute: keep a gap between calls."""
        with self.lock:
            wait = self.min_gap - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def _call(self, prompt: str) -> tuple[str, int, int]:
        last = "unknown"
        max_out = self.cfg.get("max_output_tokens", 800)
        for attempt in range(5):
            self._wait_turn()
            try:
                if self.provider == "anthropic":
                    r = self.client.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={"x-api-key": self.key, "anthropic-version": "2023-06-01",
                                 "content-type": "application/json"},
                        json={"model": self.model, "max_tokens": max_out, "system": SYSTEM_PROMPT,
                              "messages": [{"role": "user", "content": prompt}]},
                    )
                    if r.status_code == 200:
                        d = r.json()
                        text = "".join(b.get("text", "") for b in d.get("content", []))
                        return text, d["usage"]["input_tokens"], d["usage"]["output_tokens"]
                else:
                    body = {"model": self.model, "max_tokens": max_out,
                            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                         {"role": "user", "content": prompt}]}
                    if self.provider == "openai":
                        body["response_format"] = {"type": "json_object"}
                    r = self.client.post(f"{self.p['base_url']}/chat/completions",
                                         headers={"Authorization": f"Bearer {self.key}"}, json=body)
                    if r.status_code == 200:
                        d = r.json()
                        usage = d.get("usage") or {}
                        return (d["choices"][0]["message"].get("content") or "",
                                usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
                if r.status_code not in (429, 500, 502, 503, 529):
                    raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:200]}")
                last = f"HTTP {r.status_code}"
            except httpx.HTTPError as e:
                last = type(e).__name__
            with self.lock:
                self.runlog.add("llm", "retries")
            time.sleep(min(60, 5 * (2 ** attempt)))  # 5, 10, 20, 40, 60 s (free tiers need patience)
        raise RuntimeError(f"LLM gave up after retries ({last})")


def is_candidate(doc: Document, trigger_terms: list[str]) -> bool:
    low = (doc.title + " " + doc.text).lower()
    return any(t.lower() in low for t in trigger_terms)


def build_prompt(doc: Document, signals: dict[str, Signal], max_chars: int) -> str:
    sig_lines = "\n".join(
        f"- {s.id}: {s.meaning} | e.g. " + "; ".join(f'"{e}"' for e in s.indirect_examples)
        for s in signals.values()
    )
    lines, used = [], 0
    for i, sent in enumerate(sentences(doc.text), 1):
        if used + len(sent) > max_chars:
            break
        lines.append(f"{i}. {sent}")
        used += len(sent)
    return TASK_PROMPT.format(signals=sig_lines, company=doc.company_name, title=doc.title,
                              source_type=doc.source_type, lines="\n".join(lines))


def parse_matches(text: str) -> list[dict]:
    """Read the JSON the model returned. Bad JSON = no matches (never guess)."""
    m = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    items = data.get("matches", []) if isinstance(data, dict) else []
    return [x for x in items if isinstance(x, dict)]