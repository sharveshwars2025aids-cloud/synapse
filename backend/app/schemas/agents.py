from typing import Literal

from pydantic import BaseModel, ConfigDict


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposalOutput(StrictModel):
    title: str
    summary: str
    steps: list[str]
    assumptions: list[str]
    risks: list[str]
    claims_to_research: list[str]


class ResearchQueryPlan(StrictModel):
    queries: list[str]


class ResearchFinding(StrictModel):
    claim: str
    source_title: str
    source_url: str
    source_excerpt: str
    relevance: str


class ResearchOutput(StrictModel):
    search_status: Literal["used", "partial", "unavailable"]
    search_status_note: str
    findings: list[ResearchFinding]
    unsupported_claims: list[str]
    knowledge_gaps: list[str]


class CritiqueIssue(StrictModel):
    issue_id: str
    target_proposal: Literal["strategist", "innovator"]
    severity: Literal["blocking", "major", "minor"]
    objection: str
    basis: str
    requested_revision: str


class CritiqueOutput(StrictModel):
    issues: list[CritiqueIssue]
    overall_notes: str


class AppealRebuttal(StrictModel):
    target_issue_id: str
    change_or_evidence: str
    source_urls: list[str]


class AppealOutput(StrictModel):
    revised_proposal: ProposalOutput
    rebuttals: list[AppealRebuttal]


class ProposalDecision(StrictModel):
    target_proposal: Literal["strategist", "innovator"]
    outcome: Literal["accept", "revise", "reject"]
    rationale_summary: str
    accepted_strengths: list[str]
    blocking_issue_ids: list[str]
    unresolved_concerns: list[str]


class JudgeOutput(StrictModel):
    decisions: list[ProposalDecision]
    recommend_appeal: bool
    rationale: str


class SynthesisContribution(StrictModel):
    recommendation: str
    rationale: str
    supporting_points: list[str]
    caveats: list[str]
    unresolved_disagreements: list[str]