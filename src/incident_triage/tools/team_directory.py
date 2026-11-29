"""Team Directory tool: the sole authority for team identity and contact details."""

from __future__ import annotations

from typing import Any

from incident_triage.matching import TextIndex
from incident_triage.models import Team


class UnknownTeamError(KeyError):
    """Raised for any team name that is not an exact Team Directory entry."""


class TeamDirectory:
    def __init__(self, teams: list[Team]) -> None:
        self._by_name = {t.team: t for t in teams}
        self._index = TextIndex(
            {t.team: f"{t.team} {t.owns} {t.typical_symptoms_reported}" for t in teams}
        )

    @property
    def names(self) -> list[str]:
        return list(self._by_name)

    def get(self, name: str) -> Team | None:
        """Exact, case-sensitive lookup. No fuzzy matching: guardrails depend on this."""
        return self._by_name.get(name)

    def require(self, name: str) -> Team:
        team = self.get(name)
        if team is None:
            raise UnknownTeamError(name)
        return team

    def catch_all(self) -> Team | None:
        return next((t for t in self._by_name.values() if t.catch_all), None)

    def search(self, query: str, limit: int = 3) -> dict[str, Any]:
        """Tool entry point: ranked candidate teams with scores and the terms that matched."""
        matches = []
        for name, score, terms in self._index.search(query)[:limit]:
            t = self._by_name[name]
            matches.append(
                {
                    "team": t.team,
                    "owns": t.owns,
                    "score": score,
                    "matched_terms": terms,
                    "on_call_contact": t.on_call_contact,
                    "escalation_channel": t.escalation_channel,
                }
            )
        fb = self.catch_all()
        catch_all = (
            {
                "team": fb.team,
                "on_call_contact": fb.on_call_contact,
                "escalation_channel": fb.escalation_channel,
            }
            if fb
            else None
        )
        return {"matches": matches, "catch_all_team": catch_all}
