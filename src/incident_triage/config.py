"""Environment-driven configuration. No secrets are read from or written to files in the repo."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env loader (KEY=VALUE lines). Existing environment variables win."""
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _default_data_dir() -> Path:
    cwd = Path.cwd() / "data"
    return cwd if cwd.is_dir() else Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "mock"  # mock | openai
    llm_model: str = "gpt-4o-mini"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    data_source: str = "local"  # local | sheets
    data_dir: Path = Path("data")
    google_sheet_id: str = ""
    google_service_account_file: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            llm_provider=env.get("LLM_PROVIDER", "mock").lower(),
            llm_model=env.get("LLM_MODEL", "gpt-4o-mini"),
            openai_api_key=env.get("OPENAI_API_KEY", ""),
            openai_base_url=env.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            data_source=env.get("DATA_SOURCE", "local").lower(),
            data_dir=Path(env["INCIDENT_TRIAGE_DATA_DIR"])
            if env.get("INCIDENT_TRIAGE_DATA_DIR")
            else _default_data_dir(),
            google_sheet_id=env.get("GOOGLE_SHEET_ID", ""),
            google_service_account_file=env.get("GOOGLE_SERVICE_ACCOUNT_FILE", ""),
        )
