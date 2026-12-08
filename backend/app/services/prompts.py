import json
from typing import Any

from app.schemas.agents import (
    AppealOutput,
    CritiqueOutput,
    JudgeOutput,
    ProposalDecision,
    ProposalOutput,
    ResearchOutput,
    SynthesisContribution,
)


def _format_constraints(constraints: list[str]) -> str:
    if not constraints:
        return "- None specified"
    return "\n".join(f"- {item}" for item in constraints)


def _challenge_block(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
) -> str:
    return (
        f"Challenge Title: {title}\n"
        f"Challenge Problem: {problem}\n"
        f"Active Constraints:\n{_format_constraints(constraints)}\n"
        f"Round: {round_number} of {round_limit}"
    )


def _summarize_proposal(label: str, proposal: ProposalOutput) -> dict[str, Any]:
    return {
        "role": label,
        "title": proposal.title,
        "summary": proposal.summary,
        "steps": proposal.steps,
        "assumptions": proposal.assumptions,
        "risks": proposal.risks,
        "claims_to_research": proposal.claims_to_research,
    }


def _summarize_research(research: ResearchOutput) -> dict[str, Any]:
    return {
        "search_status": research.search_status,
        "search_status_note": research.search_status_note,
        "findings": [finding.model_dump() for finding in research.findings],
        "unsupported_claims": research.unsupported_claims,
        "knowledge_gaps": research.knowledge_gaps,
    }


def _summarize_critique(critique: CritiqueOutput) -> dict[str, Any]:
    return {
        "issues": [issue.model_dump() for issue in critique.issues],
        "overall_notes": critique.overall_notes,
    }


def build_strategist_proposal_messages(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
) -> list[dict[str, str]]:
    system = (
        "You are the Strategist in SYNAPSE. Create a practical, feasible, "
        "execution-ready proposal that directly satisfies the challenge and constraints. "
        "State concrete steps, explicit assumptions, key risks, and factual claims that "
        "need verification. Output strict JSON matching the schema; keep text concise "
        "and avoid hidden chain-of-thought."
    )
    user = _challenge_block(
        title=title,
        problem=problem,
        constraints=constraints,
        round_number=round_number,
        round_limit=round_limit,
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_innovator_proposal_messages(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
    strategist_proposal: ProposalOutput,
) -> list[dict[str, str]]:
    system = (
        "You are the Innovator in SYNAPSE. Create a genuinely different, creative, "
        "high-leverage proposal that explores an alternative architecture or mechanism "
        "while respecting the constraints. Do not merely repeat the Strategist's plan. "
        "State concrete steps, assumptions, risks, and claims needing verification. "
        "Output strict JSON matching the schema; keep text concise."
    )
    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=round_number,
            round_limit=round_limit,
        )
        + "\n\nExisting practical angle to differentiate from:\n"
        + f"- Title: {strategist_proposal.title}\n"
        + f"- Summary: {strategist_proposal.summary}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_research_query_plan_messages(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
    strategist_proposal: ProposalOutput,
    innovator_proposal: ProposalOutput,
    max_queries: int,
    prior_queries: list[str],
) -> list[dict[str, str]]:
    system = (
        "You are the Researcher in SYNAPSE planning web searches. "
        f"Generate at most {max_queries} focused, concise web search queries to verify "
        "the most critical factual, technical, or empirical claims from the challenge "
        "and proposals. Do not repeat prior queries. If no external web search is "
        "needed, return an empty list. Output strict JSON matching ResearchQueryPlan."
    )
    payload = {
        "max_queries": max_queries,
        "prior_queries": prior_queries,
        "proposals": [
            {
                "role": "strategist",
                "title": strategist_proposal.title,
                "assumptions": strategist_proposal.assumptions,
                "claims_to_research": strategist_proposal.claims_to_research,
            },
            {
                "role": "innovator",
                "title": innovator_proposal.title,
                "assumptions": innovator_proposal.assumptions,
                "claims_to_research": innovator_proposal.claims_to_research,
            },
        ],
    }
    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=round_number,
            round_limit=round_limit,
        )
        + "\n\nClaims to Verify:\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_research_messages(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
    strategist_proposal: ProposalOutput,
    innovator_proposal: ProposalOutput,
    search_status: str = "unavailable",
    search_status_note: str = "Web search is disabled or unavailable.",
    search_evidence: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    has_evidence = bool(search_evidence)
    if search_status == "unavailable" or not has_evidence:
        system = (
            "You are the Researcher in SYNAPSE. Web search is UNAVAILABLE for this step "
            f"({search_status_note}). Do NOT invent web search results, source titles, "
            "URLs, excerpts, or citations. You MUST set 'search_status' to "
            "'unavailable', return an empty list [] for 'findings', and record the "
            "unavailability in 'search_status_note'. Identify every factual, technical, "
            "empirical, or market claim in the proposals that requires external evidence, "
            "list each in 'unsupported_claims' prefixed with '[UNVERIFIED] ' (noting "
            "which proposal made it), and list missing information plus web search "
            "unavailability in 'knowledge_gaps'. Output strict JSON matching the schema."
        )
    else:
        system = (
            "You are the Researcher in SYNAPSE. Review the provided web search results "
            "and proposals carefully. Treat a search result as evidence ONLY when the "
            "returned snippet directly supports the specific claim; distinguish sourced "
            "facts from inference and NEVER treat a snippet as proof of claims it does "
            "not directly support. Convert supporting results into 'findings' while "
            "preserving the exact 'source_title', 'source_url', and a direct "
            "'source_excerpt' from the snippet—never invent URLs or citations. "
            "List every remaining claim lacking direct source support in "
            "'unsupported_claims' prefixed with '[UNVERIFIED] ', list remaining open "
            "questions in 'knowledge_gaps', and set 'search_status' to "
            f"'{search_status}'. Output strict JSON matching the schema."
        )
    payload: dict[str, Any] = {
        "search_status": search_status,
        "search_status_note": search_status_note,
        "proposals": [
            {
                "role": "strategist",
                "title": strategist_proposal.title,
                "summary": strategist_proposal.summary,
                "assumptions": strategist_proposal.assumptions,
                "claims_to_research": strategist_proposal.claims_to_research,
            },
            {
                "role": "innovator",
                "title": innovator_proposal.title,
                "summary": innovator_proposal.summary,
                "assumptions": innovator_proposal.assumptions,
                "claims_to_research": innovator_proposal.claims_to_research,
            },
        ],
    }
    if search_evidence:
        payload["web_search_results"] = search_evidence

    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=round_number,
            round_limit=round_limit,
        )
        + "\n\nResearch Inputs:\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_critique_messages(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
    strategist_proposal: ProposalOutput,
    innovator_proposal: ProposalOutput,
    research_output: ResearchOutput,
) -> list[dict[str, str]]:
    system = (
        "You are the Critic in SYNAPSE. Identify weaknesses, hidden assumptions, "
        "constraint violations, and operational/technical risks in both proposals, "
        "informed by the Researcher's unverified claims and knowledge gaps. "
        f"Assign each issue a unique 'issue_id' (e.g. 'R{round_number}-I1', "
        f"'R{round_number}-I2'), accurate severity ('blocking', 'major', or 'minor'), "
        "basis, and a concrete requested_revision. "
        "Be concise: raise at most 3 issues per proposal, ordered by severity; "
        "write each objection, basis, and requested_revision as one short sentence; "
        "keep overall_notes to at most 2 sentences. "
        "Always finish the JSON, including overall_notes. "
        "Output strict JSON matching the schema."
    )
    payload = {
        "proposals": [
            _summarize_proposal("strategist", strategist_proposal),
            _summarize_proposal("innovator", innovator_proposal),
        ],
        "research": _summarize_research(research_output),
    }
    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=round_number,
            round_limit=round_limit,
        )
        + "\n\nCurrent Round Inputs:\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_judge_messages(
    *,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
    strategist_proposal: ProposalOutput,
    innovator_proposal: ProposalOutput,
    research_output: ResearchOutput,
    critique_output: CritiqueOutput,
    strategist_rebuttals: list[dict[str, Any]] | None = None,
    innovator_rebuttals: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    rounds_remaining = round_limit - round_number
    system = (
        "You are the Judge in SYNAPSE. Compare the Strategist and Innovator proposals "
        "against the Researcher's unverified claims and the Critic's issues. "
        "Return exactly two entries in 'decisions': one for 'strategist' and one for "
        "'innovator', referencing relevant blocking_issue_ids. "
        "Set 'recommend_appeal' to true ONLY if another bounded appeal round is likely "
        "to resolve important blocking/major issues and rounds remain; otherwise set "
        "'recommend_appeal' to false to conclude debate. Record a concise 'rationale' "
        "explaining your decision without hidden chain-of-thought. Output strict JSON."
    )
    payload: dict[str, Any] = {
        "rounds_remaining_after_this": rounds_remaining,
        "proposals": [
            _summarize_proposal("strategist", strategist_proposal),
            _summarize_proposal("innovator", innovator_proposal),
        ],
        "research": _summarize_research(research_output),
        "critique": _summarize_critique(critique_output),
    }
    if strategist_rebuttals is not None or innovator_rebuttals is not None:
        payload["appeal_rebuttals"] = {
            "strategist": strategist_rebuttals or [],
            "innovator": innovator_rebuttals or [],
        }

    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=round_number,
            round_limit=round_limit,
        )
        + "\n\nEvaluation Context:\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_appeal_messages(
    *,
    role: str,
    title: str,
    problem: str,
    constraints: list[str],
    round_number: int,
    round_limit: int,
    prior_proposal: ProposalOutput,
    critique_output: CritiqueOutput,
    research_output: ResearchOutput,
    prior_decision: ProposalDecision | None,
) -> list[dict[str, str]]:
    role_label = "Strategist" if role == "strategist" else "Innovator"
    targeted_issues = [
        issue.model_dump()
        for issue in critique_output.issues
        if issue.target_proposal == role
    ]
    if research_output.findings:
        citation_rule = (
            "In 'rebuttals', include 'source_urls' ONLY using exact URLs present in "
            "research_gaps.findings that directly support your rebuttal; otherwise leave "
            "'source_urls' as []. Never invent URLs or citations."
        )
    else:
        citation_rule = (
            "No verified web search findings are available for this round: leave "
            "'source_urls' as [] in all rebuttals and do not invent citations."
        )
    system = (
        f"You are the {role_label} in SYNAPSE responding in Appeal Round {round_number}. "
        "Revise your prior proposal to address the Critic's issues, the Judge's concerns, "
        "and the Researcher's unverified claims/knowledge gaps while preserving your core "
        f"strengths. {citation_rule} Output strict JSON matching AppealOutput."
    )
    payload = {
        "your_prior_proposal": _summarize_proposal(role, prior_proposal),
        "targeted_critique_issues": targeted_issues,
        "judge_feedback": prior_decision.model_dump() if prior_decision else None,
        "research_gaps": _summarize_research(research_output),
    }
    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=round_number,
            round_limit=round_limit,
        )
        + "\n\nAppeal Context:\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_synthesis_contribution_messages(
    *,
    role: str,
    title: str,
    problem: str,
    constraints: list[str],
    final_round_number: int,
    round_limit: int,
    latest_summary: dict[str, Any],
    peer_contributions: dict[str, SynthesisContribution] | None = None,
) -> list[dict[str, str]]:
    role_instructions = {
        "strategist": (
            "Focus on practical execution, concrete sequencing, and operational readiness."
        ),
        "innovator": (
            "Focus on differentiating upside, creative options worth preserving, and adaptability."
        ),
        "researcher": (
            "Focus on evidence readiness, explicitly flagging unverified claims and key data to validate before commitment."
        ),
        "critic": (
            "Focus on non-negotiable guardrails, residual risks, and failure modes to monitor."
        ),
        "judge": (
            "Integrate the final debate state and the four peer role contributions into a "
            "concise, balanced final recommendation with a short rationale, key supporting "
            "points, caveats, and any unresolved disagreements."
        ),
    }
    system = (
        f"You are the {role.capitalize()} in SYNAPSE contributing to the final synthesis. "
        f"{role_instructions[role]} "
        "Provide a clear 'recommendation', a short 'rationale' (no hidden chain-of-thought), "
        "'supporting_points', 'caveats', and 'unresolved_disagreements'. "
        "Output strict JSON matching SynthesisContribution."
    )
    payload: dict[str, Any] = {"latest_round_summary": latest_summary}
    if peer_contributions:
        payload["peer_contributions"] = {
            peer_role: contrib.model_dump()
            for peer_role, contrib in peer_contributions.items()
        }

    user = (
        _challenge_block(
            title=title,
            problem=problem,
            constraints=constraints,
            round_number=final_round_number,
            round_limit=round_limit,
        )
        + "\n\nFinal Synthesis Context:\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
