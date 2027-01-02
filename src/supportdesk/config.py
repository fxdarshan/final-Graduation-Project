"""Settings read from environment variables (architecture section 22)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

MODES = ("dry_run", "live")
LLM_MODES = ("auto", "off")


@dataclass(frozen=True)
class Settings:
    publish_mode: str
    data_dir: Path
    model_cache: Path
    require_model: bool  # refuse to start without embeddings
    trials: bool  # Phase 0 trial routes
    port: int
    llm_mode: str = "auto"
    passcode_hash: str = ""  # from `python -m supportdesk.gate.auth`; empty means no sign-in
    public_host: str = ""  # the host name the app is served at; empty accepts any
    proxy_header: str = ""  # such as x-forwarded-for, only behind a trusted proxy
    review_salt: str = field(default="", repr=False)  # PULSE_SALT, the same one Pulse used
    root: Path = Path(__file__).resolve().parents[2]  # holds data/ and config/


def load(env: Mapping[str, str] = os.environ) -> Settings:
    mode = env.get("PUBLISH_MODE", "dry_run")
    if mode not in MODES:
        raise ValueError(f"PUBLISH_MODE must be one of {', '.join(MODES)}")
    llm_mode = env.get("LLM_MODE", "auto")
    if llm_mode not in LLM_MODES:
        raise ValueError(f"LLM_MODE must be one of {', '.join(LLM_MODES)}")
    root = {"root": Path(env["APP_ROOT"])} if env.get("APP_ROOT") else {}
    return Settings(
        **root,
        llm_mode=llm_mode,
        passcode_hash=env.get("APPROVER_PASSCODE_HASH", "").strip(),
        public_host=env.get("PUBLIC_HOST", "").strip().lower(),
        proxy_header=env.get("TRUSTED_PROXY_HEADER", "").strip().lower(),
        review_salt=env.get("PULSE_SALT", "").strip(),
        publish_mode=mode,
        data_dir=Path(env.get("DATA_DIR", "data/local")),
        model_cache=Path(env.get("MODEL_CACHE", ".cache/models")),
        require_model=env.get("REQUIRE_MODEL") == "1",
        trials=env.get("TRIALS") == "1",
        port=int(env.get("PORT", "8000")),
    )
