"""Tool registry exposed to the agent: JSON schemas for the model and a call dispatcher."""

from __future__ import annotations

import json
from typing import Any

from incident_triage.tools.incident_history import IncidentHistory
from incident_triage.tools.sources import DataSource, check_integrity
from incident_triage.tools.team_directory import TeamDirectory, UnknownTeamError

__all__ = ["IncidentHistory", "ToolRegistry", "TeamDirectory", "UnknownTeamError", "build_tools"]

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_team_directory",
            "description": (
                "Look up which team owns a problem and how to contact it. Returns ranked candidate "
                "teams with exact team names, on-call contact and escalation channel. Always call "
                "this first; team names and contacts may only come from this tool."
            ),
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Incident symptoms"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_incident_history",
            "description": (
                "Check whether similar symptoms occurred in a past incident. Returns the real "
                "incident id, resolving team, root cause and resolution, or match=null. Call it "
                "only when the symptoms plausibly relate to a production fault; skip it for "
                "clearly unrelated reports. Never invent an incident id."
            ),
            "parameters": {
                "type": "object",
                "properties": {"symptoms": {"type": "string", "description": "Incident symptoms"}},
                "required": ["symptoms"],
            },
        },
    },
]


class ToolRegistry:
    def __init__(self, directory: TeamDirectory, history: IncidentHistory) -> None:
        self.directory = directory
        self.history = history
        self.calls: list[tuple[str, dict[str, Any]]] = []

    @property
    def specs(self) -> list[dict[str, Any]]:
        return TOOL_SPECS

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        """Execute a tool call from the model; always returns a JSON string."""
        self.calls.append((name, arguments))
        if name == "search_team_directory":
            result = self.directory.search(str(arguments.get("query", "")))
        elif name == "search_incident_history":
            result = self.history.search(str(arguments.get("symptoms", "")))
        else:
            result = {"error": f"unknown tool '{name}'"}
        return json.dumps(result)

    def called(self, name: str) -> bool:
        return any(n == name for n, _ in self.calls)


def build_tools(source: DataSource) -> ToolRegistry:
    teams, incidents = source.load_teams(), source.load_incidents()
    check_integrity(teams, incidents)
    return ToolRegistry(TeamDirectory(teams), IncidentHistory(incidents))
