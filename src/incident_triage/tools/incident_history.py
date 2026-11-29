"""Incident History tool: finds comparable past incidents, or reports that there are none."""

from __future__ import annotations

from typing import Any

from incident_triage.matching import TextIndex
from incident_triage.models import HistoricalIncident

# Minimum cosine score to call something a match. Calibrated against data/incident_history.json:
# genuine paraphrases score >= 0.51, near-misses and unrelated text score <= 0.28
# (see tests/test_tools_and_sources.py).
MIN_MATCH_SCORE = 0.30


class IncidentHistory:
    def __init__(self, incidents: list[HistoricalIncident]) -> None:
        self._by_id = {i.incident_id: i for i in incidents}
        self._index = TextIndex(
            {i.incident_id: f"{i.symptoms_reported} {i.root_cause}" for i in incidents}
        )

    @property
    def ids(self) -> list[str]:
        return list(self._by_id)

    def get(self, incident_id: str) -> HistoricalIncident | None:
        return self._by_id.get(incident_id)

    def search(self, symptoms: str, min_score: float = MIN_MATCH_SCORE) -> dict[str, Any]:
        """Tool entry point. `match` is None when nothing clears the threshold."""
        for incident_id, score, terms in self._index.search(symptoms):
            if score < min_score:
                break
            inc = self._by_id[incident_id]
            return {
                "match": {
                    "incident_id": inc.incident_id,
                    "symptoms_reported": inc.symptoms_reported,
                    "resolving_team": inc.resolving_team,
                    "root_cause": inc.root_cause,
                    "resolution": inc.resolution,
                    "score": score,
                    "matched_terms": terms,
                }
            }
        return {"match": None}
