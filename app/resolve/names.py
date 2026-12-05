"""Company name cleaning, so "ACME Mfg. Inc." and "Acme Manufacturing" get the same key."""

import re
from difflib import SequenceMatcher


class NameCleaner:
    def __init__(self, cfg: dict):
        self.expand = {k.lower(): v.lower() for k, v in (cfg.get("expand") or {}).items()}
        self.drop = {w.lower() for w in cfg.get("drop_words", [])}
        self.threshold = cfg.get("fuzzy_threshold", 0.92)

    def words(self, name: str) -> list[str]:
        s = (name or "").lower().replace("&", " & ")
        s = re.sub(r"\(.*?\)", " ", s)                 # "(DLT)" etc.
        tokens = re.findall(r"[a-z0-9&]+", s)
        tokens = [self.expand.get(t, t) for t in tokens]
        expanded = " ".join(tokens).split()             # expansions may add words ("and")
        out = [t for t in expanded if t not in self.drop]
        return out or expanded                          # never return empty for a real name

    def key(self, name: str) -> str:
        return " ".join(self.words(name))

    def same(self, key_a: str, key_b: str) -> bool:
        if not key_a or not key_b:
            return False
        if key_a == key_b:
            return True
        a, b = key_a.split(), key_b.split()
        if a[0] != b[0]:                                # first word must agree ("acme ...")
            return False
        return SequenceMatcher(None, key_a, key_b).ratio() >= self.threshold


def display_name(variants: list[str]) -> str:
    """Pick the nicest spelling: mixed case, no abbreviations ("Mfg."), most common, then shortest."""
    def score(n: str):
        mixed = n != n.upper() and n != n.lower()
        return (mixed, "." not in n, variants.count(n), -len(n))
    return max(set(variants), key=score)
