"""Source registry. To add a new source:
1. create app/sources/<name>.py with a class that extends BaseSource and implements fetch()
2. add it to SOURCES below
3. add a block for it under `sources:` in config/sources.yaml
"""

from app.runlog import RunLog
from app.sources.adzuna import AdzunaSource
from app.sources.base import BaseSource
from app.sources.greenhouse import GreenhouseSource
from app.sources.lever import LeverSource
from app.sources.sec_edgar import SecEdgarSource

SOURCES: dict[str, type[BaseSource]] = {
    "adzuna": AdzunaSource,
    "greenhouse": GreenhouseSource,
    "lever": LeverSource,
    "sec_edgar": SecEdgarSource,
}


def build_sources(cfg: dict, runlog: RunLog, use_cache: bool = True,
                  only: list[str] | None = None) -> list[BaseSource]:
    """Create one connector object for each enabled source in config/sources.yaml.

    `only` limits it to the named sources. Unknown source names are logged as errors.
    """
    out = []
    for name, scfg in (cfg.get("sources") or {}).items():
        if only and name not in only:
            continue
        if not scfg.get("enabled", True):
            continue
        if name not in SOURCES:
            runlog.error(name, "no connector registered for this source")
            continue
        out.append(SOURCES[name](
            scfg, runlog,
            http_cfg=cfg.get("http"),
            cache_dir=cfg.get("cache_dir", "data/cache"),
            use_cache=use_cache,
        ))
    return out
