"""Run log: what each run did (requests, docs, errors, retries, cache hits).
LLM tokens and cost are added in Step 2."""

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


class RunLog:
    def __init__(self, run_id: str | None = None):
        self.run_id = run_id or datetime.now().strftime("%Y%m%d-%H%M%S")
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.sources: dict[str, Counter] = defaultdict(Counter)
        self.counters: Counter = Counter()
        self.errors: list[dict] = []
        self.llm = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}

    def add(self, source: str, key: str, n: int = 1) -> None:
        self.sources[source][key] += n

    def count(self, key: str, n: int = 1) -> None:
        self.counters[key] += n

    def error(self, source: str, message: str) -> None:
        self.sources[source]["errors"] += 1
        self.errors.append({
            "source": source,
            "message": message,
            "at": datetime.now(timezone.utc).isoformat(),
        })

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "sources": {k: dict(v) for k, v in self.sources.items()},
            "counters": dict(self.counters),
            "errors": self.errors,
            "llm": self.llm,
        }

    def save(self, folder: str = "data/runs") -> Path:
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        out = path / f"{self.run_id}.json"
        out.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return out

    def summary(self) -> str:
        cols = ["docs", "requests", "cache_hits", "retries", "errors"]
        lines = [f"Run {self.run_id}", f"{'source':<12}" + "".join(f"{c:>12}" for c in cols)]
        for name, c in self.sources.items():
            lines.append(f"{name:<12}" + "".join(f"{c.get(k, 0):>12}" for k in cols))
        for k, v in self.counters.items():
            lines.append(f"  {k}: {v}")
        for e in self.errors[:10]:
            lines.append(f"  ERROR [{e['source']}] {e['message']}")
        if len(self.errors) > 10:
            lines.append(f"  ... and {len(self.errors) - 10} more errors (see run file)")
        return "\n".join(lines)