"""Data sources for the Team Directory and Incident History.

The tools depend only on the DataSource protocol, so local JSON (development, tests, CI) and
Google Sheets (production) are interchangeable.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

from incident_triage.models import HistoricalIncident, Team

TEAM_TAB = "Team Directory"
HISTORY_TAB = "Incident History"


class DataIntegrityError(ValueError):
    """The loaded data violates an invariant the guardrails rely on."""


class DataSource(Protocol):
    def load_teams(self) -> list[Team]: ...
    def load_incidents(self) -> list[HistoricalIncident]: ...


def check_integrity(teams: list[Team], incidents: list[HistoricalIncident]) -> None:
    names = [t.team for t in teams]
    if not teams:
        raise DataIntegrityError("Team Directory is empty")
    if len(set(names)) != len(names):
        raise DataIntegrityError("Team Directory contains duplicate team names")
    ids = [t.team_id for t in teams if t.team_id]
    if len(set(ids)) != len(ids):
        raise DataIntegrityError("Team Directory contains duplicate team ids")
    ids = [i.incident_id for i in incidents]
    if len(set(ids)) != len(ids):
        raise DataIntegrityError("Incident History contains duplicate incident ids")
    unknown = {i.resolving_team for i in incidents} - set(names)
    if unknown:
        raise DataIntegrityError(f"Incident History references unknown teams: {sorted(unknown)}")


class LocalJsonSource:
    def __init__(self, data_dir: str | Path) -> None:
        self._dir = Path(data_dir)

    def _read(self, name: str) -> list[dict[str, Any]]:
        return json.loads((self._dir / name).read_text(encoding="utf-8"))

    def load_teams(self) -> list[Team]:
        return [Team.model_validate(r) for r in self._read("team_directory.json")]

    def load_incidents(self) -> list[HistoricalIncident]:
        return [HistoricalIncident.model_validate(r) for r in self._read("incident_history.json")]


class GoogleSheetsSource:
    """Reads the two tabs of one spreadsheet via gspread.

    Authentication is delegated to gspread/google-auth: a service-account key file path
    (GOOGLE_SERVICE_ACCOUNT_FILE) or the interactive OAuth flow, which stores its token in the
    user's config directory, never in this repository.
    """

    def __init__(
        self, sheet_id: str, service_account_file: str = "", client: Any | None = None
    ) -> None:
        if not sheet_id:
            raise ValueError("GOOGLE_SHEET_ID is required when DATA_SOURCE=sheets")
        self._sheet_id = sheet_id
        self._sa_file = service_account_file
        self._client = client

    def _spreadsheet(self) -> Any:
        if self._client is None:
            try:
                import gspread
            except ImportError as exc:  # pragma: no cover - depends on optional extra
                raise RuntimeError(
                    "Google Sheets support needs the optional extra: pip install '.[sheets]'"
                ) from exc
            self._client = (
                gspread.service_account(filename=self._sa_file)
                if self._sa_file
                else gspread.oauth()
            )
        return self._client.open_by_key(self._sheet_id)

    def _records(self, tab: str) -> list[dict[str, Any]]:
        rows = self._spreadsheet().worksheet(tab).get_all_records()
        return [{k: ("" if v is None else str(v).strip()) for k, v in r.items()} for r in rows]

    def load_teams(self) -> list[Team]:
        return [Team.model_validate(r) for r in self._records(TEAM_TAB)]

    def load_incidents(self) -> list[HistoricalIncident]:
        return [HistoricalIncident.model_validate(r) for r in self._records(HISTORY_TAB)]
