import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, TypeVar

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.core.config import get_settings
from app.db.models import SessionRecord, TurnRecord
from app.schemas.agents import (
    AppealOutput,
    CritiqueOutput,
    JudgeOutput,
    ProposalDecision,
    ProposalOutput,
    ResearchOutput,
    ResearchQueryPlan,
    SynthesisContribution,
)
from app.schemas.session import (
    FinalSynthesisRead,
    RoleSynthesisRead,
    SessionRead,
    SynthesisConfirmResponse,
    WorkflowResumeResponse,
    WorkflowRunResponse,
)
from app.services.groq_client import (
    GroqService,
    ModelExecutionError,
    StructuredCompletionResult,
)
from app.services.progress import ProgressEvent, ProgressEventType, SessionProgressHub
from app.services.prompts import (
    build_appeal_messages,
    build_critique_messages,
    build_innovator_proposal_messages,
    build_judge_messages,
    build_research_messages,
    build_research_query_plan_messages,
    build_strategist_proposal_messages,
    build_synthesis_contribution_messages,
)
from app.services.web_search import TavilySearchService, WebSearchService

CONFIRMATION_QUESTION = "Ready for final synthesis?"
MAX_WORKFLOW_ROUNDS = 3
# Critic emits issues for two proposals plus notes; 1600 was too tight once
# reasoning tokens were counted. The client may retry once up to its own cap.
CRITIC_MAX_COMPLETION_TOKENS = 3000
SYNTHESIS_PEER_ROLES = ("strategist", "innovator", "researcher", "critic")
ALL_ROLES = ("strategist", "innovator", "researcher", "critic", "judge")

TModel = TypeVar("TModel", bound=BaseModel)


class WorkflowStateError(Exception):
    def __init__(self, *, http_status: int, detail: str) -> None:
        super().__init__(detail)
        self.http_status = http_status
        self.detail = detail


def _format_turn_content(role: str, step_name: str, parsed: BaseModel) -> str:
    if isinstance(parsed, ProposalOutput):
        return f"{parsed.title}: {parsed.summary}"
    if isinstance(parsed, AppealOutput):
        return (
            f"Revised {parsed.revised_proposal.title} "
            f"({len(parsed.rebuttals)} rebuttal(s)): "
            f"{parsed.revised_proposal.summary}"
        )
    if isinstance(parsed, ResearchOutput):
        return (
            f"[search={parsed.search_status}] {len(parsed.findings)} finding(s), "
            f"{len(parsed.unsupported_claims)} unverified claim(s), "
            f"{len(parsed.knowledge_gaps)} gap(s). {parsed.search_status_note}"
        ).strip()
    if isinstance(parsed, CritiqueOutput):
        return (
            f"Raised {len(parsed.issues)} issue(s). {parsed.overall_notes}"
        ).strip()
    if isinstance(parsed, JudgeOutput):
        action = "Appeal recommended" if parsed.recommend_appeal else "Debate concluded"
        return f"{action}: {parsed.rationale}"
    if isinstance(parsed, SynthesisContribution):
        return f"[{role}/{step_name}] {parsed.recommendation} — {parsed.rationale}"
    return str(parsed)


def _normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


@dataclass
class _RunSearchState:
    remaining_queries: int
    blocked_reason: str | None = None
    prior_queries: list[str] = field(default_factory=list)
    seen_normalized: set[str] = field(default_factory=set)


def _normalize_research_output(
    output: ResearchOutput,
    model_id: str | None,
    *,
    expected_status: Literal["used", "partial", "unavailable"],
    expected_note: str,
    allowed_urls: set[str],
) -> ResearchOutput:
    if not allowed_urls and output.findings:
        raise ModelExecutionError(
            error_code="UNEXPECTED_RESEARCH_CITATIONS",
            message=(
                "Researcher returned search findings when no web search results "
                "were available."
            ),
            http_status=502,
            model_id=model_id,
        )

    for finding in output.findings:
        if _normalize_url(finding.source_url) not in allowed_urls:
            raise ModelExecutionError(
                error_code="UNGROUNDED_RESEARCH_CITATION",
                message=(
                    "Researcher cited a source URL not present in web search results."
                ),
                http_status=502,
                model_id=model_id,
            )

    normalized_claims = [
        claim
        if "unverified" in claim.lower()
        else f"[UNVERIFIED] {claim}"
        for claim in output.unsupported_claims
    ]
    knowledge_gaps = list(output.knowledge_gaps)
    if expected_status == "unavailable" and expected_note:
        joined = " ".join(knowledge_gaps).lower()
        if "unavailable" not in joined:
            knowledge_gaps.append(f"Web research unavailable: {expected_note}")

    return ResearchOutput(
        search_status=expected_status,
        search_status_note=expected_note,
        findings=output.findings,
        unsupported_claims=normalized_claims,
        knowledge_gaps=knowledge_gaps,
    )


def _validate_appeal_output(
    output: AppealOutput,
    model_id: str | None,
    *,
    allowed_urls: set[str],
) -> AppealOutput:
    for rebuttal in output.rebuttals:
        for url in rebuttal.source_urls:
            if _normalize_url(url) not in allowed_urls:
                raise ModelExecutionError(
                    error_code="UNGROUNDED_APPEAL_CITATION",
                    message=(
                        "Appeal rebuttal cited a source URL not present in "
                        "current round research findings."
                    ),
                    http_status=502,
                    model_id=model_id,
                )
    return output


def _validate_judge_output(
    output: JudgeOutput, model_id: str | None
) -> JudgeOutput:
    targets = [decision.target_proposal for decision in output.decisions]
    if len(targets) != 2 or set(targets) != {"strategist", "innovator"}:
        raise ModelExecutionError(
            error_code="INVALID_STRUCTURED_OUTPUT",
            message=(
                "Judge output must include exactly one decision each for "
                "strategist and innovator."
            ),
            http_status=502,
            model_id=model_id,
        )
    return output


def extract_final_synthesis(session: SessionRecord) -> FinalSynthesisRead | None:
    if session.status != "COMPLETED":
        return None

    synthesis_turns = [
        turn
        for turn in session.turns
        if turn.step_name == "synthesis"
        and turn.status == "COMPLETED"
        and turn.payload is not None
    ]
    if not synthesis_turns:
        return None

    contributions_by_role: dict[str, SynthesisContribution] = {}
    role_reads: list[RoleSynthesisRead] = []
    for turn in synthesis_turns:
        contribution = SynthesisContribution.model_validate(turn.payload)
        contributions_by_role[turn.agent_role] = contribution
        role_reads.append(
            RoleSynthesisRead(
                agent_role=turn.agent_role,
                contribution=contribution,
            )
        )

    judge_contribution = contributions_by_role.get("judge")
    if judge_contribution is None:
        return None

    return FinalSynthesisRead(
        recommendation=judge_contribution.recommendation,
        rationale=judge_contribution.rationale,
        supporting_points=judge_contribution.supporting_points,
        caveats=judge_contribution.caveats,
        unresolved_disagreements=judge_contribution.unresolved_disagreements,
        role_contributions=role_reads,
    )


def build_session_read(session: SessionRecord) -> SessionRead:
    session_read = SessionRead.model_validate(session)
    session_read.final_synthesis = extract_final_synthesis(session)
    if session.status == "FAILED":
        failed_turns = [t for t in session.turns if t.status == "FAILED"]
        if failed_turns:
            latest_failed = failed_turns[-1]
            session_read.error_code = latest_failed.error_code
            session_read.error_message = latest_failed.content
    return session_read


class SynapseWorkflowService:
    def __init__(
        self,
        db: DbSession,
        groq_service: GroqService,
        web_search: WebSearchService | None = None,
        progress_hub: SessionProgressHub | None = None,
    ) -> None:
        self.db = db
        self.groq = groq_service
        self.settings = get_settings()
        self.web_search: WebSearchService = web_search or TavilySearchService(
            settings=self.settings
        )
        self.progress = progress_hub or SessionProgressHub()

    def _acquire_run_or_raise(self, session_id: str) -> None:
        if not self.progress.try_acquire_run(session_id):
            raise WorkflowStateError(
                http_status=409,
                detail="A workflow run is already in progress for this session.",
            )

    async def _emit(
        self,
        *,
        event_type: ProgressEventType,
        session_id: str,
        status: str,
        message: str,
        round_number: int | None = None,
        step_name: str | None = None,
        agent_role: str | None = None,
        sequence_number: int | None = None,
        error_code: str | None = None,
        confirmation_question: str | None = None,
    ) -> None:
        await self.progress.publish(
            ProgressEvent(
                type=event_type,
                session_id=session_id,
                status=status,
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                sequence_number=sequence_number,
                message=message,
                error_code=error_code,
                confirmation_question=confirmation_question,
            )
        )

    def _get_session_or_raise(self, session_id: str) -> SessionRecord:
        session = self.db.get(SessionRecord, session_id)
        if session is None:
            raise WorkflowStateError(http_status=404, detail="Session not found")
        return session

    def _effective_round_limit(self, session: SessionRecord) -> int:
        configured = min(
            session.round_limit,
            self.settings.max_rounds,
            MAX_WORKFLOW_ROUNDS,
        )
        return max(configured, 1)

    def _next_sequence_number(self, session_id: str) -> int:
        max_seq = self.db.scalar(
            select(func.coalesce(func.max(TurnRecord.sequence_number), 0)).where(
                TurnRecord.session_id == session_id
            )
        )
        return int(max_seq or 0) + 1

    def _check_daily_token_budget(self) -> None:
        budget = self.settings.daily_token_budget
        if budget <= 0:
            return

        utc_day_start = datetime.now(timezone.utc).replace(
            tzinfo=None, hour=0, minute=0, second=0, microsecond=0
        )
        used_tokens = self.db.scalar(
            select(
                func.coalesce(
                    func.sum(
                        func.coalesce(TurnRecord.prompt_tokens, 0)
                        + func.coalesce(TurnRecord.completion_tokens, 0)
                    ),
                    0,
                )
            ).where(TurnRecord.created_at >= utc_day_start)
        )
        if int(used_tokens or 0) >= budget:
            raise ModelExecutionError(
                error_code="DAILY_TOKEN_BUDGET_EXCEEDED",
                message="Daily token budget exhausted.",
                http_status=429,
                model_id=None,
            )

    def _save_completed_turn(
        self,
        *,
        session: SessionRecord,
        round_number: int,
        step_name: str,
        agent_role: str,
        result: StructuredCompletionResult[TModel],
        normalized_payload: TModel | None = None,
    ) -> TurnRecord:
        model_obj = normalized_payload if normalized_payload is not None else result.parsed
        turn = TurnRecord(
            session_id=session.id,
            sequence_number=self._next_sequence_number(session.id),
            round_number=round_number,
            step_name=step_name,
            agent_role=agent_role,
            content=_format_turn_content(agent_role, step_name, model_obj),
            payload=model_obj.model_dump(),
            model_id=result.model_id,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cached_tokens=result.cached_tokens,
            status="COMPLETED",
            error_code=None,
        )
        self.db.add(turn)
        self.db.commit()
        self.db.refresh(turn)
        return turn

    def _save_failed_turn_and_session(
        self,
        *,
        session: SessionRecord,
        round_number: int,
        step_name: str,
        agent_role: str,
        exc: ModelExecutionError,
    ) -> TurnRecord:
        turn = TurnRecord(
            session_id=session.id,
            sequence_number=self._next_sequence_number(session.id),
            round_number=round_number,
            step_name=step_name,
            agent_role=agent_role,
            content=exc.message,
            payload=None,
            model_id=exc.model_id,
            prompt_tokens=None,
            completion_tokens=None,
            cached_tokens=None,
            status="FAILED",
            error_code=exc.error_code,
        )
        self.db.add(turn)
        session.status = "FAILED"
        self.db.commit()
        self.db.refresh(turn)
        return turn

    async def _execute_step(
        self,
        *,
        session: SessionRecord,
        round_number: int,
        step_name: str,
        agent_role: str,
        messages: list[dict[str, str]],
        response_model: type[TModel],
        schema_name: str,
        max_completion_tokens: int = 1600,
        post_validate: Any | None = None,
        emit_started: bool = True,
    ) -> TModel:
        if emit_started:
            await self._emit(
                event_type="agent_started",
                session_id=session.id,
                status=session.status,
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                message=f"{agent_role.capitalize()} started {step_name}.",
            )
        try:
            self._check_daily_token_budget()
            result = await self.groq.run_structured(
                messages=messages,
                response_model=response_model,
                schema_name=schema_name,
                max_completion_tokens=max_completion_tokens,
            )
            parsed = result.parsed
            if post_validate is not None:
                parsed = post_validate(parsed, result.model_id)
            elif isinstance(parsed, JudgeOutput):
                parsed = _validate_judge_output(parsed, result.model_id)  # type: ignore[assignment]

            saved_turn = self._save_completed_turn(
                session=session,
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                result=result,
                normalized_payload=parsed,
            )
            await self._emit(
                event_type="agent_completed",
                session_id=session.id,
                status=session.status,
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                sequence_number=saved_turn.sequence_number,
                message=f"{agent_role.capitalize()} completed {step_name}.",
            )
            return parsed
        except ModelExecutionError as exc:
            failed_turn = self._save_failed_turn_and_session(
                session=session,
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                exc=exc,
            )
            await self._emit(
                event_type="failed",
                session_id=session.id,
                status="FAILED",
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                sequence_number=failed_turn.sequence_number,
                error_code=exc.error_code,
                message=exc.message,
            )
            raise
        except Exception as exc:
            internal_exc = ModelExecutionError(
                error_code="INTERNAL_WORKFLOW_ERROR",
                message="Workflow execution failed due to an internal error.",
                http_status=500,
                model_id=None,
            )
            failed_turn = self._save_failed_turn_and_session(
                session=session,
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                exc=internal_exc,
            )
            await self._emit(
                event_type="failed",
                session_id=session.id,
                status="FAILED",
                round_number=round_number,
                step_name=step_name,
                agent_role=agent_role,
                sequence_number=failed_turn.sequence_number,
                error_code=internal_exc.error_code,
                message=internal_exc.message,
            )
            raise internal_exc from exc

    async def _execute_research_step(
        self,
        *,
        session: SessionRecord,
        round_number: int,
        round_limit: int,
        strategist_proposal: ProposalOutput,
        innovator_proposal: ProposalOutput,
        search_state: _RunSearchState,
    ) -> ResearchOutput:
        await self._emit(
            event_type="agent_started",
            session_id=session.id,
            status=session.status,
            round_number=round_number,
            step_name="research",
            agent_role="researcher",
            message="Researcher started research.",
        )

        search_status: Literal["used", "partial", "unavailable"] = "unavailable"
        search_status_note = ""
        search_evidence: list[dict[str, Any]] = []
        allowed_urls: set[str] = set()

        available, _, unavailable_reason = self.web_search.check_availability()
        if not available:
            search_status_note = (
                unavailable_reason or "Web search is disabled or unconfigured."
            )
            search_state.blocked_reason = search_status_note
        elif search_state.blocked_reason is not None:
            search_status_note = search_state.blocked_reason
        elif search_state.remaining_queries <= 0:
            search_status_note = (
                f"Per-run web search limit ({self.settings.web_search_max_queries_per_run}) "
                "reached; web research unavailable."
            )
        else:
            round_budget = (
                min(search_state.remaining_queries, 2)
                if round_number < round_limit and search_state.remaining_queries > 1
                else search_state.remaining_queries
            )
            try:
                self._check_daily_token_budget()
                plan_result = await self.groq.run_structured(
                    messages=build_research_query_plan_messages(
                        title=session.title,
                        problem=session.problem,
                        constraints=session.active_constraints,
                        round_number=round_number,
                        round_limit=round_limit,
                        strategist_proposal=strategist_proposal,
                        innovator_proposal=innovator_proposal,
                        max_queries=round_budget,
                        prior_queries=search_state.prior_queries,
                    ),
                    response_model=ResearchQueryPlan,
                    schema_name="research_query_plan",
                    max_completion_tokens=400,
                )
            except ModelExecutionError as exc:
                failed_turn = self._save_failed_turn_and_session(
                    session=session,
                    round_number=round_number,
                    step_name="research",
                    agent_role="researcher",
                    exc=exc,
                )
                await self._emit(
                    event_type="failed",
                    session_id=session.id,
                    status="FAILED",
                    round_number=round_number,
                    step_name="research",
                    agent_role="researcher",
                    sequence_number=failed_turn.sequence_number,
                    error_code=exc.error_code,
                    message=exc.message,
                )
                raise

            planned_queries: list[str] = []
            for raw_query in plan_result.parsed.queries:
                clean = raw_query.strip()
                norm = clean.lower()
                if (
                    clean
                    and norm not in search_state.seen_normalized
                    and norm not in {q.lower() for q in planned_queries}
                ):
                    planned_queries.append(clean)
                if len(planned_queries) >= round_budget:
                    break

            attempted = 0
            succeeded = 0
            failure_reasons: list[str] = []

            for query in planned_queries:
                if search_state.remaining_queries <= 0:
                    break
                attempted += 1
                search_state.remaining_queries -= 1
                search_state.seen_normalized.add(query.lower())
                search_state.prior_queries.append(query)

                resp = await self.web_search.search(query)
                if resp.available:
                    succeeded += 1
                    search_evidence.append(
                        {
                            "query": resp.query,
                            "results": [
                                {
                                    "title": item.title,
                                    "url": item.url,
                                    "snippet": item.snippet,
                                }
                                for item in resp.results
                            ],
                        }
                    )
                    for item in resp.results:
                        norm_url = _normalize_url(item.url)
                        if norm_url:
                            allowed_urls.add(norm_url)
                else:
                    reason = resp.unavailable_reason or "Web search unavailable."
                    failure_reasons.append(reason)
                    if resp.stop_for_workflow:
                        search_state.blocked_reason = reason
                        break

            if attempted == 0:
                search_status = "unavailable"
                search_status_note = "No new web search queries were required."
            elif succeeded == attempted and not search_state.blocked_reason:
                search_status = "used"
                if allowed_urls:
                    search_status_note = (
                        f"Executed {succeeded} basic web search(es) via Tavily."
                    )
                else:
                    search_status_note = (
                        f"Executed {succeeded} basic web search(es) via Tavily; "
                        "no matching results returned."
                    )
            elif succeeded > 0:
                search_status = "partial"
                detail = search_state.blocked_reason or (
                    failure_reasons[-1] if failure_reasons else "Some searches failed."
                )
                search_status_note = (
                    f"Executed {succeeded}/{attempted} web search(es); {detail}"
                )
            else:
                search_status = "unavailable"
                search_status_note = search_state.blocked_reason or (
                    failure_reasons[-1]
                    if failure_reasons
                    else "Web search unavailable; claims marked unverified."
                )

        return await self._execute_step(
            session=session,
            round_number=round_number,
            step_name="research",
            agent_role="researcher",
            messages=build_research_messages(
                title=session.title,
                problem=session.problem,
                constraints=session.active_constraints,
                round_number=round_number,
                round_limit=round_limit,
                strategist_proposal=strategist_proposal,
                innovator_proposal=innovator_proposal,
                search_status=search_status,
                search_status_note=search_status_note,
                search_evidence=search_evidence,
            ),
            response_model=ResearchOutput,
            schema_name="research_output",
            post_validate=lambda parsed, model_id: _normalize_research_output(
                parsed,
                model_id,
                expected_status=search_status,
                expected_note=search_status_note,
                allowed_urls=allowed_urls,
            ),
            emit_started=False,
        )

    def _restore_search_state(self, session: SessionRecord) -> _RunSearchState:
        state = _RunSearchState(
            remaining_queries=self.settings.web_search_max_queries_per_run
        )
        for turn in session.turns:
            if (
                turn.status == "COMPLETED"
                and turn.step_name == "research"
                and turn.payload is not None
            ):
                res = ResearchOutput.model_validate(turn.payload)
                match = re.search(r"Executed\s+(\d+)", res.search_status_note)
                if match:
                    state.remaining_queries = max(
                        0, state.remaining_queries - int(match.group(1))
                    )
                lowered = res.search_status_note.lower()
                if any(
                    term in lowered
                    for term in (
                        "quota",
                        "limit exhausted",
                        "authentication",
                        "disabled",
                        "rate limit",
                        "per-run web search limit",
                    )
                ):
                    state.blocked_reason = res.search_status_note
        return state

    async def _run_debate_loop(
        self, session: SessionRecord, *, resume: bool
    ) -> WorkflowRunResponse:
        round_limit = self._effective_round_limit(session)
        completed_map: dict[tuple[int, str, str], TurnRecord] = (
            {
                (t.round_number, t.step_name, t.agent_role): t
                for t in session.turns
                if t.status == "COMPLETED" and t.payload is not None
            }
            if resume
            else {}
        )
        search_state = (
            self._restore_search_state(session)
            if resume
            else _RunSearchState(
                remaining_queries=self.settings.web_search_max_queries_per_run
            )
        )

        announced_rounds: set[int] = set()

        async def ensure_round_started(round_num: int) -> None:
            if round_num not in announced_rounds:
                announced_rounds.add(round_num)
                if session.current_round != round_num or session.status != "RUNNING":
                    session.status = "RUNNING"
                    session.current_round = round_num
                    self.db.commit()
                await self._emit(
                    event_type="round_started",
                    session_id=session.id,
                    status="RUNNING",
                    round_number=round_num,
                    message=f"Round {round_num} started.",
                )

        if not resume:
            session.status = "RUNNING"
            session.current_round = 1
            self.db.commit()

        round_number = 1

        existing = completed_map.get((round_number, "proposal", "strategist"))
        if existing is not None:
            strategist_proposal = ProposalOutput.model_validate(existing.payload)
        else:
            await ensure_round_started(round_number)
            strategist_proposal = await self._execute_step(
                session=session,
                round_number=round_number,
                step_name="proposal",
                agent_role="strategist",
                messages=build_strategist_proposal_messages(
                    title=session.title,
                    problem=session.problem,
                    constraints=session.active_constraints,
                    round_number=round_number,
                    round_limit=round_limit,
                ),
                response_model=ProposalOutput,
                schema_name="proposal_output",
            )

        existing = completed_map.get((round_number, "proposal", "innovator"))
        if existing is not None:
            innovator_proposal = ProposalOutput.model_validate(existing.payload)
        else:
            await ensure_round_started(round_number)
            innovator_proposal = await self._execute_step(
                session=session,
                round_number=round_number,
                step_name="proposal",
                agent_role="innovator",
                messages=build_innovator_proposal_messages(
                    title=session.title,
                    problem=session.problem,
                    constraints=session.active_constraints,
                    round_number=round_number,
                    round_limit=round_limit,
                    strategist_proposal=strategist_proposal,
                ),
                response_model=ProposalOutput,
                schema_name="proposal_output",
            )

        existing = completed_map.get((round_number, "research", "researcher"))
        if existing is not None:
            research_output = ResearchOutput.model_validate(existing.payload)
        else:
            await ensure_round_started(round_number)
            research_output = await self._execute_research_step(
                session=session,
                round_number=round_number,
                round_limit=round_limit,
                strategist_proposal=strategist_proposal,
                innovator_proposal=innovator_proposal,
                search_state=search_state,
            )

        existing = completed_map.get((round_number, "critique", "critic"))
        if existing is not None:
            critique_output = CritiqueOutput.model_validate(existing.payload)
        else:
            await ensure_round_started(round_number)
            critique_output = await self._execute_step(
                session=session,
                round_number=round_number,
                step_name="critique",
                agent_role="critic",
                messages=build_critique_messages(
                    title=session.title,
                    problem=session.problem,
                    constraints=session.active_constraints,
                    round_number=round_number,
                    round_limit=round_limit,
                    strategist_proposal=strategist_proposal,
                    innovator_proposal=innovator_proposal,
                    research_output=research_output,
                ),
                response_model=CritiqueOutput,
                schema_name="critique_output",
                max_completion_tokens=CRITIC_MAX_COMPLETION_TOKENS,
            )

        existing = completed_map.get((round_number, "judge", "judge"))
        if existing is not None:
            judge_output = JudgeOutput.model_validate(existing.payload)
        else:
            await ensure_round_started(round_number)
            judge_output = await self._execute_step(
                session=session,
                round_number=round_number,
                step_name="judge",
                agent_role="judge",
                messages=build_judge_messages(
                    title=session.title,
                    problem=session.problem,
                    constraints=session.active_constraints,
                    round_number=round_number,
                    round_limit=round_limit,
                    strategist_proposal=strategist_proposal,
                    innovator_proposal=innovator_proposal,
                    research_output=research_output,
                    critique_output=critique_output,
                ),
                response_model=JudgeOutput,
                schema_name="judge_output",
            )

        while judge_output.recommend_appeal and round_number < round_limit:
            round_number += 1

            decisions_by_role: dict[str, ProposalDecision] = {
                d.target_proposal: d for d in judge_output.decisions
            }
            allowed_appeal_urls = {
                _normalize_url(finding.source_url)
                for finding in research_output.findings
                if _normalize_url(finding.source_url)
            }

            existing = completed_map.get((round_number, "appeal", "strategist"))
            if existing is not None:
                strategist_appeal = AppealOutput.model_validate(existing.payload)
            else:
                await ensure_round_started(round_number)
                strategist_appeal = await self._execute_step(
                    session=session,
                    round_number=round_number,
                    step_name="appeal",
                    agent_role="strategist",
                    messages=build_appeal_messages(
                        role="strategist",
                        title=session.title,
                        problem=session.problem,
                        constraints=session.active_constraints,
                        round_number=round_number,
                        round_limit=round_limit,
                        prior_proposal=strategist_proposal,
                        critique_output=critique_output,
                        research_output=research_output,
                        prior_decision=decisions_by_role.get("strategist"),
                    ),
                    response_model=AppealOutput,
                    schema_name="appeal_output",
                    post_validate=lambda parsed, model_id: _validate_appeal_output(
                        parsed, model_id, allowed_urls=allowed_appeal_urls
                    ),
                )

            existing = completed_map.get((round_number, "appeal", "innovator"))
            if existing is not None:
                innovator_appeal = AppealOutput.model_validate(existing.payload)
            else:
                await ensure_round_started(round_number)
                innovator_appeal = await self._execute_step(
                    session=session,
                    round_number=round_number,
                    step_name="appeal",
                    agent_role="innovator",
                    messages=build_appeal_messages(
                        role="innovator",
                        title=session.title,
                        problem=session.problem,
                        constraints=session.active_constraints,
                        round_number=round_number,
                        round_limit=round_limit,
                        prior_proposal=innovator_proposal,
                        critique_output=critique_output,
                        research_output=research_output,
                        prior_decision=decisions_by_role.get("innovator"),
                    ),
                    response_model=AppealOutput,
                    schema_name="appeal_output",
                    post_validate=lambda parsed, model_id: _validate_appeal_output(
                        parsed, model_id, allowed_urls=allowed_appeal_urls
                    ),
                )

            strategist_proposal = strategist_appeal.revised_proposal
            innovator_proposal = innovator_appeal.revised_proposal

            existing = completed_map.get((round_number, "research", "researcher"))
            if existing is not None:
                research_output = ResearchOutput.model_validate(existing.payload)
            else:
                await ensure_round_started(round_number)
                research_output = await self._execute_research_step(
                    session=session,
                    round_number=round_number,
                    round_limit=round_limit,
                    strategist_proposal=strategist_proposal,
                    innovator_proposal=innovator_proposal,
                    search_state=search_state,
                )

            existing = completed_map.get((round_number, "critique", "critic"))
            if existing is not None:
                critique_output = CritiqueOutput.model_validate(existing.payload)
            else:
                await ensure_round_started(round_number)
                critique_output = await self._execute_step(
                    session=session,
                    round_number=round_number,
                    step_name="critique",
                    agent_role="critic",
                    messages=build_critique_messages(
                        title=session.title,
                        problem=session.problem,
                        constraints=session.active_constraints,
                        round_number=round_number,
                        round_limit=round_limit,
                        strategist_proposal=strategist_proposal,
                        innovator_proposal=innovator_proposal,
                        research_output=research_output,
                    ),
                    response_model=CritiqueOutput,
                    schema_name="critique_output",
                    max_completion_tokens=CRITIC_MAX_COMPLETION_TOKENS,
                )

            existing = completed_map.get((round_number, "judge", "judge"))
            if existing is not None:
                judge_output = JudgeOutput.model_validate(existing.payload)
            else:
                await ensure_round_started(round_number)
                judge_output = await self._execute_step(
                    session=session,
                    round_number=round_number,
                    step_name="judge",
                    agent_role="judge",
                    messages=build_judge_messages(
                        title=session.title,
                        problem=session.problem,
                        constraints=session.active_constraints,
                        round_number=round_number,
                        round_limit=round_limit,
                        strategist_proposal=strategist_proposal,
                        innovator_proposal=innovator_proposal,
                        research_output=research_output,
                        critique_output=critique_output,
                        strategist_rebuttals=[
                            r.model_dump() for r in strategist_appeal.rebuttals
                        ],
                        innovator_rebuttals=[
                            r.model_dump() for r in innovator_appeal.rebuttals
                        ],
                    ),
                    response_model=JudgeOutput,
                    schema_name="judge_output",
                )

        session.current_round = round_number
        session.status = "AWAITING_CONFIRMATION"
        self.db.commit()
        self.db.refresh(session)

        await self._emit(
            event_type="awaiting_confirmation",
            session_id=session.id,
            status="AWAITING_CONFIRMATION",
            round_number=round_number,
            confirmation_question=CONFIRMATION_QUESTION,
            message=CONFIRMATION_QUESTION,
        )

        return WorkflowRunResponse(
            session=build_session_read(session),
            rounds_completed=round_number,
            appeal_recommended=judge_output.recommend_appeal,
            judge_rationale=judge_output.rationale,
            requires_confirmation=True,
            confirmation_question=CONFIRMATION_QUESTION,
        )

    async def run_debate(self, session_id: str) -> WorkflowRunResponse:
        self._acquire_run_or_raise(session_id)
        try:
            session = self._get_session_or_raise(session_id)
            if session.status != "READY":
                raise WorkflowStateError(
                    http_status=409,
                    detail=f"Session cannot be run from status '{session.status}'.",
                )
            return await self._run_debate_loop(session, resume=False)
        finally:
            self.progress.release_run(session_id)

    def _build_latest_round_summary(
        self, session: SessionRecord
    ) -> tuple[int, dict[str, Any]]:
        debate_turns = [
            turn
            for turn in session.turns
            if turn.status == "COMPLETED"
            and turn.payload is not None
            and turn.step_name in {"proposal", "appeal", "research", "critique", "judge"}
        ]
        if not debate_turns:
            raise WorkflowStateError(
                http_status=409,
                detail="No completed debate rounds found for synthesis.",
            )

        final_round = max(turn.round_number for turn in debate_turns)
        round_turns = [t for t in debate_turns if t.round_number == final_round]

        summary: dict[str, Any] = {"round_number": final_round}
        for turn in round_turns:
            if turn.step_name == "proposal":
                prop = ProposalOutput.model_validate(turn.payload)
                summary[f"{turn.agent_role}_proposal"] = {
                    "title": prop.title,
                    "summary": prop.summary,
                    "steps": prop.steps,
                    "risks": prop.risks,
                }
            elif turn.step_name == "appeal":
                appeal = AppealOutput.model_validate(turn.payload)
                summary[f"{turn.agent_role}_proposal"] = {
                    "title": appeal.revised_proposal.title,
                    "summary": appeal.revised_proposal.summary,
                    "steps": appeal.revised_proposal.steps,
                    "risks": appeal.revised_proposal.risks,
                }
            elif turn.step_name == "research":
                res = ResearchOutput.model_validate(turn.payload)
                summary["research"] = {
                    "search_status": res.search_status,
                    "search_status_note": res.search_status_note,
                    "findings": [f.model_dump() for f in res.findings],
                    "unsupported_claims": res.unsupported_claims,
                    "knowledge_gaps": res.knowledge_gaps,
                }
            elif turn.step_name == "critique":
                crit = CritiqueOutput.model_validate(turn.payload)
                summary["critique"] = {
                    "overall_notes": crit.overall_notes,
                    "blocking_or_major_issues": [
                        issue.model_dump()
                        for issue in crit.issues
                        if issue.severity in {"blocking", "major"}
                    ],
                }
            elif turn.step_name == "judge":
                judge = JudgeOutput.model_validate(turn.payload)
                summary["judge"] = judge.model_dump()

        return final_round, summary

    async def _run_synthesis_loop(
        self, session: SessionRecord, *, resume: bool
    ) -> tuple[int, SynthesisConfirmResponse]:
        final_round, latest_summary = self._build_latest_round_summary(session)
        round_limit = self._effective_round_limit(session)
        completed_map: dict[tuple[int, str, str], TurnRecord] = (
            {
                (t.round_number, t.step_name, t.agent_role): t
                for t in session.turns
                if t.status == "COMPLETED" and t.payload is not None
            }
            if resume
            else {}
        )

        session.status = "SYNTHESIZING"
        self.db.commit()
        await self._emit(
            event_type="synthesis_started",
            session_id=session.id,
            status="SYNTHESIZING",
            round_number=final_round,
            step_name="synthesis",
            message="Final synthesis started.",
        )

        peer_contributions: dict[str, SynthesisContribution] = {}
        for role in SYNTHESIS_PEER_ROLES:
            existing = completed_map.get((final_round, "synthesis", role))
            if existing is not None:
                contrib = SynthesisContribution.model_validate(existing.payload)
            else:
                contrib = await self._execute_step(
                    session=session,
                    round_number=final_round,
                    step_name="synthesis",
                    agent_role=role,
                    messages=build_synthesis_contribution_messages(
                        role=role,
                        title=session.title,
                        problem=session.problem,
                        constraints=session.active_constraints,
                        final_round_number=final_round,
                        round_limit=round_limit,
                        latest_summary=latest_summary,
                    ),
                    response_model=SynthesisContribution,
                    schema_name="synthesis_contribution",
                    max_completion_tokens=1000,
                )
            peer_contributions[role] = contrib

        existing_judge = completed_map.get((final_round, "synthesis", "judge"))
        if existing_judge is None:
            await self._execute_step(
                session=session,
                round_number=final_round,
                step_name="synthesis",
                agent_role="judge",
                messages=build_synthesis_contribution_messages(
                    role="judge",
                    title=session.title,
                    problem=session.problem,
                    constraints=session.active_constraints,
                    final_round_number=final_round,
                    round_limit=round_limit,
                    latest_summary=latest_summary,
                    peer_contributions=peer_contributions,
                ),
                response_model=SynthesisContribution,
                schema_name="synthesis_contribution",
                max_completion_tokens=1200,
            )

        session.status = "COMPLETED"
        self.db.commit()
        self.db.refresh(session)

        await self._emit(
            event_type="completed",
            session_id=session.id,
            status="COMPLETED",
            round_number=final_round,
            step_name="synthesis",
            message="Final synthesis completed.",
        )

        final_synthesis = extract_final_synthesis(session)
        return final_round, SynthesisConfirmResponse(
            session=build_session_read(session),
            synthesized=True,
            final_synthesis=final_synthesis,
        )

    async def confirm_synthesis(
        self, session_id: str, *, confirm: bool
    ) -> SynthesisConfirmResponse:
        self._acquire_run_or_raise(session_id)
        try:
            session = self._get_session_or_raise(session_id)

            if not confirm:
                if session.status not in {"READY", "AWAITING_CONFIRMATION", "FAILED"}:
                    raise WorkflowStateError(
                        http_status=409,
                        detail=f"Session cannot be ended early from status '{session.status}'.",
                    )
                session.status = "ENDED_EARLY"
                self.db.commit()
                self.db.refresh(session)
                await self._emit(
                    event_type="ended_early",
                    session_id=session.id,
                    status="ENDED_EARLY",
                    round_number=session.current_round,
                    message="Session ended early without synthesis.",
                )
                return SynthesisConfirmResponse(
                    session=build_session_read(session),
                    synthesized=False,
                    final_synthesis=None,
                )

            if session.status != "AWAITING_CONFIRMATION":
                raise WorkflowStateError(
                    http_status=409,
                    detail=(
                        f"Session must be in 'AWAITING_CONFIRMATION' status to synthesize "
                        f"(current status: '{session.status}')."
                    ),
                )

            _, response = await self._run_synthesis_loop(session, resume=False)
            return response
        finally:
            self.progress.release_run(session_id)

    async def resume_session(self, session_id: str) -> WorkflowResumeResponse:
        self._acquire_run_or_raise(session_id)
        try:
            session = self._get_session_or_raise(session_id)
            if session.status != "FAILED":
                raise WorkflowStateError(
                    http_status=409,
                    detail=(
                        f"Only sessions in 'FAILED' status can be resumed "
                        f"(current status: '{session.status}')."
                    ),
                )

            has_synthesis_attempt = any(
                t.step_name == "synthesis" for t in session.turns
            )
            if has_synthesis_attempt:
                final_round, syn_resp = await self._run_synthesis_loop(
                    session, resume=True
                )
                return WorkflowResumeResponse(
                    session=syn_resp.session,
                    resumed_phase="synthesis",
                    rounds_completed=final_round,
                    requires_confirmation=False,
                    confirmation_question=None,
                    final_synthesis=syn_resp.final_synthesis,
                )

            run_resp = await self._run_debate_loop(session, resume=True)
            return WorkflowResumeResponse(
                session=run_resp.session,
                resumed_phase="debate",
                rounds_completed=run_resp.rounds_completed,
                requires_confirmation=True,
                confirmation_question=run_resp.confirmation_question,
                final_synthesis=None,
            )
        finally:
            self.progress.release_run(session_id)
