from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from conftest import DATA_DIR

from incident_triage.llm import LLMError, OpenAICompatibleProvider
from incident_triage.models import HistoricalIncident, Team
from incident_triage.tools import UnknownTeamError, build_tools
from incident_triage.tools.sources import (
    DataIntegrityError,
    GoogleSheetsSource,
    LocalJsonSource,
    check_integrity,
)


def test_directory_search_ranks_the_owning_team_first(tools):
    top = tools.directory.search("customers charged twice after a payment timeout")["matches"][0]
    assert top["team"] == "Payments backend" and "duplicate" in top["matched_terms"]


def test_directory_rejects_unsupported_team_names(tools):
    assert tools.directory.get("Payments Backend") is None
    with pytest.raises(UnknownTeamError):
        tools.directory.require("Search Platform")


@pytest.mark.parametrize(
    ("query", "incident"),
    [
        ("customers charged twice for one order", "INC-087"),
        ("search returns empty results for products in stock", "INC-094"),
        ("checkout broken since the deployment", "INC-112"),
        ("orders not shipping and no confirmation email", "INC-118"),
    ],
)
def test_history_finds_paraphrased_incidents(tools, query, incident):
    assert tools.history.search(query)["match"]["incident_id"] == incident


@pytest.mark.parametrize("query", ["office coffee machine out of beans", "wifi is slow today", ""])
def test_history_returns_no_match_for_unrelated_text(tools, query):
    assert tools.history.search(query) == {"match": None}


def test_tool_dispatch_rejects_unknown_tool_names(tools):
    assert "unknown tool" in tools.call("delete_everything", {})


def test_integrity_check_rejects_history_pointing_at_unknown_team():
    teams = [
        Team(
            team_id="T1",
            team="A",
            owns="x",
            typical_symptoms_reported="y",
            on_call_contact="a@x.example",
            escalation_channel="#a",
        )
    ]
    incidents = [
        HistoricalIncident(
            incident_id="INC-1",
            symptoms_reported="s",
            resolving_team="Ghost team",
            root_cause="r",
            resolution="x",
        )
    ]
    with pytest.raises(DataIntegrityError, match="Ghost team"):
        check_integrity(teams, incidents)


def test_repository_data_is_internally_consistent():
    source = LocalJsonSource(DATA_DIR)
    check_integrity(source.load_teams(), source.load_incidents())


def test_sheet_csvs_match_json_data():
    """data/google_sheets/*.csv are the paste-ready copies of the JSON; keep them in sync."""
    source = LocalJsonSource(DATA_DIR)
    for fname, rows in (
        ("team_directory.csv", [t.model_dump() for t in source.load_teams()]),
        ("incident_history.csv", [i.model_dump() for i in source.load_incidents()]),
    ):
        with open(DATA_DIR / "google_sheets" / fname, newline="", encoding="utf-8") as fh:
            got = list(csv.DictReader(fh))
        assert len(got) == len(rows)
        for g, r in zip(got, rows, strict=True):
            for key, value in r.items():
                expect = ("TRUE" if value else "") if key == "catch_all" else value
                assert g[key] == expect, (fname, key)


# ---- Google Sheets source (fake client; no network, no credentials) ---------------------
class FakeWorksheet:
    def __init__(self, rows):
        self._rows = rows

    def get_all_records(self):
        return self._rows


class FakeClient:
    def __init__(self, tabs):
        self._tabs = tabs
        self.opened = None

    def open_by_key(self, key):
        self.opened = key
        outer = self

        class Sheet:
            def worksheet(self, name):
                return FakeWorksheet(outer._tabs[name])

        return Sheet()


def test_google_sheets_source_reads_both_tabs_and_feeds_the_tools():
    teams = json.loads((DATA_DIR / "team_directory.json").read_text())
    for t in teams:
        t["catch_all"] = "TRUE" if t.get("catch_all") else ""
    incidents = json.loads((DATA_DIR / "incident_history.json").read_text())
    client = FakeClient({"Team Directory": teams, "Incident History": incidents})
    tools = build_tools(GoogleSheetsSource("sheet123", client=client))
    assert client.opened == "sheet123"
    assert tools.directory.catch_all().team == "Customer support"
    assert tools.history.get("INC-087").resolving_team == "Payments backend"


def test_google_sheets_source_accepts_the_assignments_original_columns():
    """The brief's sheet has five team columns (no team_id / catch_all)."""
    cols = ("team", "owns", "typical_symptoms_reported", "on_call_contact", "escalation_channel")
    teams = [
        {k: t[k] for k in cols}
        for t in json.loads((DATA_DIR / "team_directory.json").read_text())
        if t["team"] in ("Payments backend", "Catalog and search")
    ]
    incidents = [
        i
        for i in json.loads((DATA_DIR / "incident_history.json").read_text())
        if i["incident_id"] in ("INC-087", "INC-101")
    ]
    tools = build_tools(
        GoogleSheetsSource(
            "s", client=FakeClient({"Team Directory": teams, "Incident History": incidents})
        )
    )
    assert tools.directory.names == ["Payments backend", "Catalog and search"]
    assert tools.directory.catch_all() is None


def test_google_sheets_source_requires_a_sheet_id():
    with pytest.raises(ValueError, match="GOOGLE_SHEET_ID"):
        GoogleSheetsSource("")


# ---- OpenAI-compatible provider (fake transport) ---------------------------------------
def test_openai_provider_parses_tool_calls_and_never_sends_key_in_body():
    sent = {}

    def transport(url, headers, body, timeout):
        sent.update(url=url, headers=headers, body=body)
        return {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "c1",
                                "type": "function",
                                "function": {
                                    "name": "search_team_directory",
                                    "arguments": '{"query": "q"}',
                                },
                            }
                        ],
                    }
                }
            ]
        }

    p = OpenAICompatibleProvider("k-test", "m", "https://llm.example/v1/", transport=transport)
    reply = p.chat([{"role": "user", "content": "hi"}], [])
    assert reply.tool_calls[0].name == "search_team_directory"
    assert reply.tool_calls[0].arguments == {"query": "q"}
    assert sent["url"] == "https://llm.example/v1/chat/completions"
    assert "k-test" not in json.dumps(sent["body"]) and sent["body"]["temperature"] == 0


def test_openai_provider_wraps_malformed_responses_and_needs_a_key():
    p = OpenAICompatibleProvider("k", "m", transport=lambda *a: {"unexpected": 1})
    with pytest.raises(LLMError, match="malformed"):
        p.chat([], [])
    with pytest.raises(LLMError, match="OPENAI_API_KEY"):
        OpenAICompatibleProvider("", "m")


def test_cli_returns_manual_exit_code_and_rejects_bad_input(capsys):
    from incident_triage.main import main

    assert main(["--description", "short"]) == 2
    assert "Invalid incident input" in capsys.readouterr().err
    examples = Path(__file__).resolve().parents[1] / "examples" / "sample-incidents.json"
    assert main(["--file", str(examples), "--name", "search-empty-results"]) == 0
    assert "SEND TO:  Catalog and search" in capsys.readouterr().out
