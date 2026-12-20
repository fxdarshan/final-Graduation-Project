"""Settings read from environment variables (architecture section 22)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MODES = ("dry_run", "live")


@dataclass(frozen=True)
class Settings:
    publish_mode: str
    data_dir: Path
    model_cache: Path
    require_model: bool  # refuse to start without embeddings
    trials: bool  # Phase 0 trial routes
    port: int


def load(env: Mapping[str, str] = os.environ) -> Settings:
    mode = env.get("PUBLISH_MODE", "dry_run")
    if mode not in MODES:
        raise ValueError(f"PUBLISH_MODE must be one of {', '.join(MODES)}")
    return Settings(
        publish_mode=mode,
        data_dir=Path(env.get("DATA_DIR", "data/local")),
        model_cache=Path(env.get("MODEL_CACHE", ".cache/models")),
        require_model=env.get("REQUIRE_MODEL") == "1",
        trials=env.get("TRIALS") == "1",
        port=int(env.get("PORT", "8000")),
    )
