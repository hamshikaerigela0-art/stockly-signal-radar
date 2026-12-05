"""Scoring and ranking. Every number can be traced: each company keeps a line-by-line breakdown.

  evidence points = strength weight x confidence x recency
  signal points   = best evidence for that signal
                    x (1 + small bonus for repeats, capped)
                    x source-diversity multiplier (job posting AND 10-K)
  company score   = sum of signal points x breadth multiplier (more DIFFERENT signals)
  tier            = Hot / Warm / Watch (Hot needs a strong, confident signal)
"""

from collections import defaultdict
from datetime import date

from pydantic import BaseModel, Field

from app.models import Company, Match


class SignalScore(BaseModel):
    signal_id: str
    signal_name: str
    strength: str
    points: float
    best_confidence: float
    documents: int
    source_types: list[str]
    last_seen: str | None
    explanation: str


class ScoredCompany(BaseModel):
    company: Company
    score: float
    tier: str
    rank: int = 0
    signals: list[SignalScore] = Field(default_factory=list)
    breakdown: list[str] = Field(default_factory=list)
    stockly_modules: list[str] = Field(default_factory=list)
    last_seen: str | None = None
    persona: str | None = None       # sales hand-off (Step 5)
    outreach: str | None = None


def recency_factor(published: str | None, cfg: dict, today: date) -> tuple[float, str]:
    try:
        age = max(0, (today - date.fromisoformat(published[:10])).days)
    except (TypeError, ValueError):
        f = cfg.get("undated_factor", 0.5)
        return f, "undated"
    f = 0.5 ** (age / cfg.get("half_life_days", 90))
    return f, f"{age} days old"


def score_company(c: Company, matches: list[Match], cfg: dict, today: date | None = None) -> ScoredCompany:
    today = today or date.today()
    weights = cfg["strength_weights"]
    by_signal: dict[str, list[Match]] = defaultdict(list)
    for m in matches:
        by_signal[m.signal_id].append(m)

    sig_scores: list[SignalScore] = []
    for sid, ms in by_signal.items():
        best, best_line = 0.0, ""
        for m in ms:
            rf, age_txt = recency_factor(m.published_at, cfg.get("recency", {}), today)
            pts = weights.get(m.strength, 0) * m.confidence * rf
            if pts > best:
                best = pts
                best_line = (f"{weights.get(m.strength, 0)} ({m.strength}) x {m.confidence:.2f} conf "
                             f"x {rf:.2f} recency ({age_txt})")
        docs = len({m.doc_id for m in ms})
        repeat = min(cfg.get("repeat_bonus_cap", 0.15), cfg.get("repeat_bonus_per_extra_doc", 0.05) * (docs - 1))
        stypes = sorted({m.source_type for m in ms})
        div = cfg.get("source_diversity_multiplier", 1.25) if len(stypes) > 1 else 1.0
        points = best * (1 + repeat) * div

        expl = best_line
        if repeat:
            expl += f" x {1 + repeat:.2f} ({docs} documents)"
        if div > 1:
            expl += f" x {div:.2f} (confirmed by {' + '.join(stypes)})"
        expl += f" = {points:.2f}"
        sig_scores.append(SignalScore(
            signal_id=sid, signal_name=ms[0].signal_name, strength=ms[0].strength, points=round(points, 2),
            best_confidence=max(m.confidence for m in ms), documents=docs, source_types=stypes,
            last_seen=max((m.published_at for m in ms if m.published_at), default=None), explanation=expl))

    sig_scores.sort(key=lambda s: -s.points)
    base = sum(s.points for s in sig_scores)
    n = len(sig_scores)
    breadth = 1 + min(cfg.get("breadth_bonus_cap", 0.6), cfg.get("breadth_bonus_per_extra_signal", 0.15) * max(0, n - 1))
    score = round(base * breadth, 2)

    breakdown = [f"{s.signal_name}: {s.explanation}" for s in sig_scores]
    breakdown.append(f"Sum of signals = {base:.2f}")
    if breadth > 1:
        breakdown.append(f"Breadth: {n} different signals -> x {breadth:.2f}")
    breakdown.append(f"Score = {score:.2f}")

    tier, why = assign_tier(score, matches, cfg.get("tiers", {}))
    breakdown.append(f"Tier = {tier} ({why})")

    modules = []
    for s in sig_scores:
        for m in by_signal[s.signal_id][0].stockly_alignment:
            if m not in modules:
                modules.append(m)
    return ScoredCompany(company=c, score=score, tier=tier, signals=sig_scores, breakdown=breakdown,
                         stockly_modules=modules,
                         last_seen=max((s.last_seen for s in sig_scores if s.last_seen), default=None))


def assign_tier(score: float, matches: list[Match], tiers: dict) -> tuple[str, str]:
    for name in ("hot", "warm"):
        t = tiers.get(name, {})
        strong = [m for m in matches
                  if m.strength in t.get("needs_strength", []) and m.confidence >= t.get("min_confidence", 0)]
        if score >= t.get("min_score", 0) and strong:
            return name.capitalize(), f"score >= {t['min_score']} and has a {strong[0].strength} signal"
    if score >= tiers.get("warm", {}).get("min_score", 4):
        return "Watch", "score is high but only weaker signals (Conditional/Low/Medium-high)"
    return "Watch", "low score"


def rank(companies: list[Company], matches: list[Match], cfg: dict, today: date | None = None) -> list[ScoredCompany]:
    by_company: dict[str, list[Match]] = defaultdict(list)
    for m in matches:
        by_company[m.company_id].append(m)
    out = []
    for c in companies:
        if cfg.get("only_icp", True) and not c.in_icp:
            continue
        ms = by_company.get(c.company_id)
        if ms:
            out.append(score_company(c, ms, cfg, today))
    order = {"Hot": 0, "Warm": 1, "Watch": 2}
    out.sort(key=lambda s: (order[s.tier], -s.score))
    for i, s in enumerate(out, 1):
        s.rank = i
    return out
