from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agents import SynthesisContribution


class SessionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    problem: str = Field(min_length=1)
    active_constraints: list[str] = Field(default_factory=list)


class TurnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sequence_number: int
    round_number: int
    step_name: str
    agent_role: str
    content: str
    payload: dict[str, Any] | None
    model_id: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    cached_tokens: int | None
    status: str
    error_code: str | None = None
    created_at: datetime


class RoleSynthesisRead(BaseModel):
    agent_role: str
    contribution: SynthesisContribution


class FinalSynthesisRead(BaseModel):
    recommendation: str
    rationale: str
    supporting_points: list[str]
    caveats: list[str]
    unresolved_disagreements: list[str]
    role_contributions: list[RoleSynthesisRead]


class SessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    problem: str
    active_constraints: list[str]
    status: str
    current_round: int
    round_limit: int
    created_at: datetime
    updated_at: datetime
    turns: list[TurnRead] = Field(default_factory=list)
    confirmation_question: str | None = None
    final_synthesis: FinalSynthesisRead | None = None
    error_code: str | None = None
    error_message: str | None = None


class WorkflowRunResponse(BaseModel):
    session: SessionRead
    rounds_completed: int
    appeal_recommended: bool
    judge_rationale: str
    requires_confirmation: bool
    confirmation_question: str


class SynthesisConfirmRequest(BaseModel):
    confirm: bool


class SynthesisConfirmResponse(BaseModel):
    session: SessionRead
    synthesized: bool
    final_synthesis: FinalSynthesisRead | None = None


class WorkflowResumeResponse(BaseModel):
    session: SessionRead
    resumed_phase: Literal["debate", "synthesis"]
    rounds_completed: int
    requires_confirmation: bool
    confirmation_question: str | None = None
    final_synthesis: FinalSynthesisRead | None = None