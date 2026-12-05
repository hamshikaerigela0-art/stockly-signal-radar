"""Load the signal list from config/signals.yaml (not from code)."""

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

VALID_STRENGTHS = {"Very high", "High", "Medium-high", "Conditional", "Low"}


@dataclass
class Signal:
    id: str
    name: str
    strength: str
    stockly_alignment: list[str]
    meaning: str = ""
    direct_keywords: list[str] = field(default_factory=list)
    direct_confidence: float = 0.85
    exclude_context: list[str] = field(default_factory=list)      # same sentence
    exclude_doc_context: list[str] = field(default_factory=list)  # anywhere in the document
    indirect_examples: list[str] = field(default_factory=list)
    pattern: dict | None = None
    regexes: list[re.Pattern] = field(default_factory=list, repr=False)


def load_signals(path: str = "config/signals.yaml") -> dict[str, Signal]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    out: dict[str, Signal] = {}
    for raw in data["signals"]:
        s = Signal(**{k: v for k, v in raw.items() if k in Signal.__dataclass_fields__})
        if s.strength not in VALID_STRENGTHS:
            raise ValueError(f"signal {s.id}: strength must be one of {sorted(VALID_STRENGTHS)}")
        if s.id in out:
            raise ValueError(f"duplicate signal id: {s.id}")
        s.regexes = [re.compile(p, re.IGNORECASE) for p in s.direct_keywords]
        out[s.id] = s
    return out
