from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


def _env(name: str, default: str | None = None) -> str | None:
    val = os.environ.get(name)
    return val if val not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    database_url: str
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b-instruct"
    min_confidence: float = 0.6
    keywords_file: str = "config/keywords.yaml"
    collect_interval_min: int = 120
    lookback_hours: int = 6
    x_mode: str = "off"  # off | triggered | always
    x_bearer_token: str | None = None
    x_monthly_budget_usd: float = 30.0
    x_cost_per_post: float = 0.005
    x_max_results: int = 20
    digest_hour: int = 7
    output_dir: str = "output"
    signal_url: str | None = None
    signal_number: str | None = None
    signal_recipients: list[str] = field(default_factory=list)
    body_retention_days: int = 14

    @property
    def x_post_budget(self) -> int:
        """How many post reads the monthly budget allows."""
        return int(self.x_monthly_budget_usd / self.x_cost_per_post)

    @classmethod
    def from_env(cls) -> "Settings":
        db = _env("DATABASE_URL")
        if not db:
            raise SystemExit("DATABASE_URL is missing (see .env.example)")
        mode = (_env("X_MODE", "off") or "off").lower()
        if mode not in {"off", "triggered", "always"}:
            raise SystemExit(f"invalid X_MODE: {mode}")
        if mode != "off" and not _env("X_BEARER_TOKEN"):
            raise SystemExit("X_MODE is active, but X_BEARER_TOKEN is missing")
        recipients = [r.strip() for r in (_env("SIGNAL_RECIPIENTS", "") or "").split(",") if r.strip()]
        return cls(
            database_url=db,
            ollama_url=_env("OLLAMA_URL", cls.ollama_url),
            ollama_model=_env("OLLAMA_MODEL", cls.ollama_model),
            min_confidence=float(_env("MIN_CONFIDENCE", "0.6")),
            keywords_file=_env("KEYWORDS_FILE", cls.keywords_file),
            collect_interval_min=int(_env("COLLECT_INTERVAL_MIN", "120")),
            lookback_hours=int(_env("LOOKBACK_HOURS", "6")),
            x_mode=mode,
            x_bearer_token=_env("X_BEARER_TOKEN"),
            x_monthly_budget_usd=float(_env("X_MONTHLY_BUDGET_USD", "30")),
            x_cost_per_post=float(_env("X_COST_PER_POST", "0.005")),
            x_max_results=max(10, min(100, int(_env("X_MAX_RESULTS", "20")))),
            digest_hour=int(_env("DIGEST_HOUR", "7")),
            output_dir=_env("OUTPUT_DIR", "output"),
            signal_url=_env("SIGNAL_URL"),
            signal_number=_env("SIGNAL_NUMBER"),
            signal_recipients=recipients,
            body_retention_days=int(_env("BODY_RETENTION_DAYS", "14")),
        )


def load_keywords(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or "languages" not in data:
        raise SystemExit(f"{path}: key 'languages' is missing")
    return data
