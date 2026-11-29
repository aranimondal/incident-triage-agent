"""Pydantic contracts shared by every stage of the pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

Severity = Literal["low", "medium", "high"]
Urgency = Literal["new", "ongoing", "prolonged"]
Confidence = Literal["low", "medium", "high"]
SEVERITY_RANK: dict[str, int] = {"low": 0, "medium": 1, "high": 2}
NO_MATCH = "None"


class Team(BaseModel):
    """One row of the Team Directory (the only authority for team identity and contacts)."""

    # team_id and catch_all are additions to the assignment's sheet; a sheet that only has the
    # assignment's five columns must still load.
    team_id: str = ""
    team: str
    owns: str
    typical_symptoms_reported: str
    on_call_contact: str
    escalation_channel: str
    catch_all: bool = False  # receives reports that match no production team

    @field_validator("catch_all", mode="before")
    @classmethod
    def _coerce_flag(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower() in {"true", "yes", "y", "1"}
        return v or False


class HistoricalIncident(BaseModel):
    incident_id: str
    symptoms_reported: str
    resolving_team: str
    root_cause: str
    resolution: str


class IncidentInput(BaseModel):
    """Raw intake. Accepts both the assignment's field names and the n8n form's names."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    incident_description: str = Field(
        validation_alias=AliasChoices("incident_description", "error_summary")
    )
    symptoms_reported: str = Field(
        default="", validation_alias=AliasChoices("symptoms_reported", "specific_error")
    )
    severity_hint: Severity | None = None
    users_affected: int = Field(default=0, ge=0)
    minutes_since_start: int = Field(default=0, ge=0)

    @field_validator("incident_description", mode="after")
    @classmethod
    def _description(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10:
            raise ValueError("incident_description must be at least 10 characters")
        if len(v) > 2000:
            raise ValueError("incident_description must be at most 2000 characters")
        return v

    @field_validator("symptoms_reported", mode="before")
    @classmethod
    def _symptoms(cls, v: object) -> object:
        return "" if v is None else str(v).strip()[:2000]

    @field_validator("severity_hint", mode="before")
    @classmethod
    def _severity(cls, v: object) -> object:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v.strip().lower() if isinstance(v, str) else v


class EnrichedIncident(BaseModel):
    """Redacted text plus derived context. This is all the agent ever sees."""

    incident_description: str
    symptoms_reported: str
    users_affected: int
    minutes_since_start: int
    severity_hint: Severity
    severity_source: Literal["provided", "derived"]
    severity_reason: str
    urgency: Urgency
    redactions: int = 0

    @property
    def text(self) -> str:
        return f"{self.incident_description} {self.symptoms_reported}".strip()


class AgentDecision(BaseModel):
    """What the agent is allowed to say. Contact details are deliberately not a field:
    anything extra the model emits is ignored and replaced from the directory."""

    model_config = ConfigDict(extra="ignore")

    incident_summary: str
    severity: Severity
    severity_justification: str
    primary_team: str
    first_action: str
    matched_incident_id: str = NO_MATCH
    historical_learning: str | None = None
    customer_message: str
    confidence: Confidence = "medium"


class TeamContact(BaseModel):
    team_id: str
    on_call_contact: str
    escalation_channel: str


class Recommendation(BaseModel):
    """Final internal decision: validated agent output plus directory-sourced facts."""

    incident_summary: str
    severity: Severity
    severity_justification: str
    primary_team: str
    team_contact: TeamContact
    first_action: str
    matched_incident_id: str
    matched_incident: HistoricalIncident | None = None
    historical_learning: str | None = None
    customer_message: str
    confidence: Confidence


class Violation(BaseModel):
    code: str
    message: str


class LogEvent(BaseModel):
    stage: str
    attempt: int
    detail: str


class PipelineResult(BaseModel):
    status: Literal["routed", "manual_routing"]
    attempts: int
    recommendation: Recommendation | None = None
    failure_reasons: list[str] = Field(default_factory=list)
    enriched: EnrichedIncident
    log: list[LogEvent] = Field(default_factory=list)
