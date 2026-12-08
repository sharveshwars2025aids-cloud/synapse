import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import groq
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.sessions import (
    get_groq_service,
    get_progress_hub,
    get_web_search_service,
)
from app.core.config import Settings
from app.db.database import Base, get_db
from app.main import app
from app.schemas.agents import CritiqueOutput, ProposalOutput, ResearchOutput
from app.services.groq_client import (
    TRUNCATION_RETRY_TOKEN_CAP,
    GroqService,
    ModelExecutionError,
    is_fallback_eligible,
    is_output_truncation_error,
)
from app.services.prompts import build_critique_messages
from app.services.progress import SessionProgressHub
from app.services.web_search import TavilySearchService
from app.services.workflow import CRITIC_MAX_COMPLETION_TOKENS


def _fake_completion(
    payload: dict,
    *,
    model: str = "openai/gpt-oss-120b",
    prompt_tokens: int = 120,
    completion_tokens: int = 80,
    cached_tokens: int = 20,
):
    return SimpleNamespace(
        model=model,
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(payload),
                    refusal=None,
                )
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            prompt_tokens_details=SimpleNamespace(cached_tokens=cached_tokens),
        ),
    )


def _proposal_payload(title: str, summary: str) -> dict:
    return {
        "title": title,
        "summary": summary,
        "steps": ["Step 1", "Step 2"],
        "assumptions": ["Team of 2 engineers"],
        "risks": ["Integration delay"],
        "claims_to_research": ["SQLite handles expected write concurrency"],
    }


def _research_payload(
    claims: list[str] | None = None,
    findings: list[dict] | None = None,
    search_status: str = "unavailable",
    search_status_note: str = "Web search is disabled (WEB_SEARCH_ENABLED=false).",
) -> dict:
    return {
        "search_status": search_status,
        "search_status_note": search_status_note,
        "findings": findings or [],
        "unsupported_claims": claims
        if claims is not None
        else ["SQLite write concurrency under burst traffic needs verification"],
        "knowledge_gaps": ["Peak concurrent write rate"],
    }


def _critique_payload(round_num: int) -> dict:
    return {
        "issues": [
            {
                "issue_id": f"R{round_num}-I1",
                "target_proposal": "strategist",
                "severity": "major",
                "objection": "Needs clearer rollback plan",
                "basis": "Deployment risk",
                "requested_revision": "Add explicit rollback steps",
            },
            {
                "issue_id": f"R{round_num}-I2",
                "target_proposal": "innovator",
                "severity": "blocking",
                "objection": "Higher operational complexity",
                "basis": "Small team constraint",
                "requested_revision": "Simplify deployment footprint",
            },
        ],
        "overall_notes": f"Round {round_num} critique notes.",
    }


def _appeal_payload(title: str, issue_id: str) -> dict:
    return {
        "revised_proposal": _proposal_payload(title, f"Revised {title}"),
        "rebuttals": [
            {
                "target_issue_id": issue_id,
                "change_or_evidence": "Addressed in revised steps",
                "source_urls": [],
            }
        ],
    }


def _judge_payload(*, recommend_appeal: bool, rationale: str) -> dict:
    outcome = "revise" if recommend_appeal else "accept"
    return {
        "decisions": [
            {
                "target_proposal": "strategist",
                "outcome": outcome,
                "rationale_summary": "Practical and constraint-aligned.",
                "accepted_strengths": ["Low operational overhead"],
                "blocking_issue_ids": [],
                "unresolved_concerns": [],
            },
            {
                "target_proposal": "innovator",
                "outcome": "revise" if recommend_appeal else "reject",
                "rationale_summary": "Creative but heavier to operate.",
                "accepted_strengths": ["High upside"],
                "blocking_issue_ids": ["R1-I2"] if recommend_appeal else [],
                "unresolved_concerns": ["Team bandwidth"],
            },
        ],
        "recommend_appeal": recommend_appeal,
        "rationale": rationale,
    }


def _synthesis_payload(role: str) -> dict:
    return {
        "recommendation": f"{role} recommends phased rollout",
        "rationale": f"{role} short rationale for phased rollout.",
        "supporting_points": [f"{role} point 1"],
        "caveats": [f"{role} caveat 1"],
        "unresolved_disagreements": [],
    }


class StubGroqService(GroqService):
    def __init__(self, handler) -> None:
        super().__init__()
        self._handler = handler
        self.calls: list[dict] = []

    async def complete_structured(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict,
        max_completion_tokens: int,
    ):
        call_info = {
            "model": model,
            "messages": messages,
            "schema_name": schema_name,
            "max_completion_tokens": max_completion_tokens,
        }
        self.calls.append(call_info)
        return self._handler(call_info, len(self.calls))


def _make_api_status_error(
    exc_cls, status_code: int, message: str
) -> groq.APIStatusError:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(status_code, request=request, json={"error": {"message": message}})
    return exc_cls(message=message, response=response, body={"error": {"message": message}})


TRUNCATION_MESSAGE = "max completion tokens reached before generating a valid document"
PARTIAL_GENERATION = '{"issues": [{"issue_id": "R1-I1", "objection": "LEAK-CANARY-PARTIAL'


def _make_truncation_error() -> groq.BadRequestError:
    """HTTP 400 as Groq returns it when a structured reply is cut off."""
    body = {
        "error": {
            "message": TRUNCATION_MESSAGE,
            "type": "invalid_request_error",
            "code": "json_validate_failed",
            "failed_generation": PARTIAL_GENERATION,
        }
    }
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(400, request=request, json=body)
    return groq.BadRequestError(
        message=f"Error code: 400 - {body}", response=response, body=body
    )


class SynapseWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_synapse.db"
        self.engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(
            bind=self.engine, autoflush=False, autocommit=False
        )

        def override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        disabled_search = TavilySearchService(
            settings=Settings(web_search_enabled=False, tavily_api_key=None)
        )
        app.dependency_overrides[get_web_search_service] = lambda: disabled_search
        self.progress_hub = SessionProgressHub()
        app.state.progress_hub = self.progress_hub
        app.dependency_overrides[get_progress_hub] = lambda: self.progress_hub
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()

    def _create_session(self) -> str:
        resp = self.client.post(
            "/api/sessions",
            json={
                "title": "Design SYNAPSE Cache",
                "problem": "Reduce redundant model calls safely.",
                "active_constraints": ["Two-engineer team", "SQLite backend"],
            },
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(data["status"], "READY")
        self.assertEqual(data["round_limit"], 3)
        return data["id"]

    def test_single_round_stop_and_confirmed_synthesis(self) -> None:
        def handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                role = "strategist" if idx == 1 else "innovator"
                return _fake_completion(_proposal_payload(f"{role}-R1", f"{role} summary"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                return _fake_completion(
                    _judge_payload(recommend_appeal=False, rationale="Round 1 is sufficient.")
                )
            if schema == "synthesis_contribution":
                sys_msg = call["messages"][0]["content"].lower()
                role = next(
                    r
                    for r in ("strategist", "innovator", "researcher", "critic", "judge")
                    if f"you are the {r}" in sys_msg
                )
                return _fake_completion(_synthesis_payload(role))
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)
        run_data = run_resp.json()

        self.assertEqual(run_data["rounds_completed"], 1)
        self.assertFalse(run_data["appeal_recommended"])
        self.assertTrue(run_data["requires_confirmation"])
        self.assertEqual(run_data["confirmation_question"], "Ready for final synthesis?")
        self.assertEqual(run_data["session"]["status"], "AWAITING_CONFIRMATION")
        self.assertEqual(len(run_data["session"]["turns"]), 5)

        research_turn = run_data["session"]["turns"][2]
        self.assertEqual(research_turn["agent_role"], "researcher")
        self.assertTrue(
            all(
                "[UNVERIFIED]" in claim
                for claim in research_turn["payload"]["unsupported_claims"]
            )
        )

        # Confirm synthesis
        confirm_resp = self.client.post(
            f"/api/sessions/{session_id}/confirm", json={"confirm": True}
        )
        self.assertEqual(confirm_resp.status_code, 200)
        confirm_data = confirm_resp.json()

        self.assertTrue(confirm_data["synthesized"])
        self.assertEqual(confirm_data["session"]["status"], "COMPLETED")
        self.assertEqual(len(confirm_data["session"]["turns"]), 10)
        final_syn = confirm_data["final_synthesis"]
        self.assertIsNotNone(final_syn)
        self.assertEqual(final_syn["recommendation"], "judge recommends phased rollout")
        self.assertEqual(final_syn["rationale"], "judge short rationale for phased rollout.")
        self.assertEqual(
            [c["agent_role"] for c in final_syn["role_contributions"]],
            ["strategist", "innovator", "researcher", "critic", "judge"],
        )

        # Verify GET returns persisted turns and final synthesis
        get_resp = self.client.get(f"/api/sessions/{session_id}")
        self.assertEqual(get_resp.status_code, 200)
        get_data = get_resp.json()
        self.assertEqual(len(get_data["turns"]), 10)
        self.assertIsNotNone(get_data["final_synthesis"])

    def test_bounded_appeal_rounds_never_exceed_three(self) -> None:
        def handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                if idx == 1:
                    return _fake_completion(_proposal_payload("UNIQUE_STRAT_R1", "s1"))
                return _fake_completion(_proposal_payload("UNIQUE_INNOV_R1", "i1"))
            if schema == "appeal_output":
                sys_msg = call["messages"][0]["content"]
                round_num = 2 if "Round 2" in sys_msg else 3
                if "Strategist" in sys_msg:
                    if round_num == 3:
                        # Round 3 appeal must only carry Round 2's revised proposal, not Round 1's!
                        self.assertNotIn("UNIQUE_STRAT_R1", call["messages"][1]["content"])
                        self.assertIn("STRAT_R2", call["messages"][1]["content"])
                    return _fake_completion(_appeal_payload(f"STRAT_R{round_num}", "R1-I1"))
                return _fake_completion(_appeal_payload(f"INNOV_R{round_num}", "R1-I2"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                # Always recommend appeal; orchestrator must cap at 3 rounds!
                return _fake_completion(
                    _judge_payload(recommend_appeal=True, rationale="More refinement wanted.")
                )
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)
        run_data = run_resp.json()

        self.assertEqual(run_data["rounds_completed"], 3)
        self.assertEqual(run_data["session"]["current_round"], 3)
        self.assertEqual(run_data["session"]["status"], "AWAITING_CONFIRMATION")
        self.assertEqual(run_data["confirmation_question"], "Ready for final synthesis?")
        self.assertEqual(len(run_data["session"]["turns"]), 15)

        # Verify decline preserves turns and creates no synthesis
        decline_resp = self.client.post(
            f"/api/sessions/{session_id}/confirm", json={"confirm": False}
        )
        self.assertEqual(decline_resp.status_code, 200)
        decline_data = decline_resp.json()
        self.assertFalse(decline_data["synthesized"])
        self.assertIsNone(decline_data["final_synthesis"])
        self.assertEqual(decline_data["session"]["status"], "ENDED_EARLY")
        self.assertEqual(len(decline_data["session"]["turns"]), 15)
        self.assertEqual(len(stub.calls), 15)

        # Confirming after ENDED_EARLY should return 409
        after_resp = self.client.post(
            f"/api/sessions/{session_id}/confirm", json={"confirm": True}
        )
        self.assertEqual(after_resp.status_code, 409)

    def test_fallback_used_only_on_timeout_or_transient_model_error(self) -> None:
        def handler(call, idx):
            if idx == 1:
                self.assertEqual(call["model"], "openai/gpt-oss-120b")
                req = httpx.Request("POST", "https://api.groq.com")
                raise groq.APITimeoutError(request=req)
            if idx == 2:
                self.assertEqual(call["model"], "openai/gpt-oss-20b")
                return _fake_completion(
                    _proposal_payload("Fallback Strategist", "recovered"),
                    model="openai/gpt-oss-20b",
                )
            schema = call["schema_name"]
            if schema == "proposal_output":
                return _fake_completion(_proposal_payload("Innovator", "ok"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                return _fake_completion(
                    _judge_payload(recommend_appeal=False, rationale="Done.")
                )
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)
        turns = run_resp.json()["session"]["turns"]
        self.assertEqual(turns[0]["model_id"], "openai/gpt-oss-20b")
        self.assertEqual(len(stub.calls), 6)

    def test_rate_limit_quota_does_not_trigger_fallback_and_preserves_turns(self) -> None:
        def handler(call, idx):
            if idx == 1:
                return _fake_completion(_proposal_payload("Strat", "ok"))
            raise _make_api_status_error(
                groq.RateLimitError, 429, "Tokens per day quota exceeded"
            )

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 429)
        self.assertEqual(len(stub.calls), 2)  # Never called fallback!

        get_data = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(get_data["status"], "FAILED")
        self.assertEqual(len(get_data["turns"]), 2)
        self.assertEqual(get_data["turns"][0]["status"], "COMPLETED")
        self.assertEqual(get_data["turns"][1]["status"], "FAILED")
        self.assertEqual(get_data["turns"][1]["error_code"], "MODEL_RATE_LIMIT_OR_QUOTA")

    def test_invalid_structured_output_or_fabricated_research_preserves_turns(self) -> None:
        def handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                return _fake_completion(_proposal_payload(f"Prop-{idx}", "ok"))
            if schema == "research_output":
                # Simulate model inventing a web citation while web search is disabled
                return _fake_completion(
                    _research_payload(
                        findings=[
                            {
                                "claim": "Invented stat",
                                "source_title": "Fake Source",
                                "source_url": "https://example.com/fake",
                                "source_excerpt": "Fake quote",
                                "relevance": "High",
                            }
                        ]
                    )
                )
            raise AssertionError(f"Unexpected call {idx}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 502)

        get_data = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(get_data["status"], "FAILED")
        self.assertEqual(len(get_data["turns"]), 3)
        self.assertEqual(get_data["turns"][0]["status"], "COMPLETED")
        self.assertEqual(get_data["turns"][1]["status"], "COMPLETED")
        self.assertEqual(get_data["turns"][2]["status"], "FAILED")
        self.assertEqual(
            get_data["turns"][2]["error_code"], "UNEXPECTED_RESEARCH_CITATIONS"
        )

    def test_auth_error_does_not_fallback_and_secrets_redacted(self) -> None:
        def handler(call, idx):
            raise _make_api_status_error(
                groq.AuthenticationError,
                401,
                "Invalid key gsk_secret123456789",
            )

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 502)
        self.assertNotIn("gsk_secret123456789", run_resp.text)
        self.assertEqual(len(stub.calls), 1)

    def test_provider_outage_503_does_not_fallback_but_model_503_does(self) -> None:
        def outage_handler(call, idx):
            raise _make_api_status_error(
                groq.InternalServerError,
                503,
                "Global provider outage in progress",
            )

        outage_stub = StubGroqService(outage_handler)
        app.dependency_overrides[get_groq_service] = lambda: outage_stub

        session_id = self._create_session()
        outage_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(outage_resp.status_code, 502)
        self.assertEqual(len(outage_stub.calls), 1)

        def transient_handler(call, idx):
            if idx == 1:
                raise _make_api_status_error(
                    groq.InternalServerError,
                    503,
                    "Model capacity temporarily unavailable",
                )
            if idx == 2:
                return _fake_completion(
                    _proposal_payload("Fallback Strat", "recovered"),
                    model="openai/gpt-oss-20b",
                )
            schema = call["schema_name"]
            if schema == "proposal_output":
                return _fake_completion(_proposal_payload("Innovator", "ok"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                return _fake_completion(
                    _judge_payload(recommend_appeal=False, rationale="Done.")
                )
            raise AssertionError(f"Unexpected schema: {schema}")

        transient_stub = StubGroqService(transient_handler)
        app.dependency_overrides[get_groq_service] = lambda: transient_stub

        session_id_2 = self._create_session()
        ok_resp = self.client.post(f"/api/sessions/{session_id_2}/run")
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.json()["session"]["turns"][0]["model_id"], "openai/gpt-oss-20b")

    def test_invalid_json_during_synthesis_marks_failed_and_preserves_turns(self) -> None:
        def handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                role = "strategist" if idx == 1 else "innovator"
                return _fake_completion(_proposal_payload(f"{role}-R1", "ok"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                return _fake_completion(
                    _judge_payload(recommend_appeal=False, rationale="Done.")
                )
            if schema == "synthesis_contribution":
                if idx == 7:
                    return SimpleNamespace(
                        model="openai/gpt-oss-120b",
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(content="{bad json", refusal=None)
                            )
                        ],
                        usage=None,
                    )
                return _fake_completion(_synthesis_payload("strategist"))
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)

        confirm_resp = self.client.post(
            f"/api/sessions/{session_id}/confirm", json={"confirm": True}
        )
        self.assertEqual(confirm_resp.status_code, 502)
        self.assertEqual(confirm_resp.json()["detail"]["error_code"], "INVALID_STRUCTURED_OUTPUT")

        get_data = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(get_data["status"], "FAILED")
        self.assertEqual(len(get_data["turns"]), 7)
        self.assertEqual(get_data["turns"][5]["status"], "COMPLETED")
        self.assertEqual(get_data["turns"][6]["status"], "FAILED")
        self.assertIsNone(get_data["final_synthesis"])

    def test_daily_token_budget_enforced(self) -> None:
        def handler(call, idx):
            return _fake_completion(
                _proposal_payload("Strat", "ok"),
                prompt_tokens=100,
                completion_tokens=100,
            )

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        with patch.object(stub.settings, "daily_token_budget", 150):
            session_id = self._create_session()
            run_resp = self.client.post(f"/api/sessions/{session_id}/run")
            self.assertEqual(run_resp.status_code, 429)
            self.assertEqual(run_resp.json()["detail"]["error_code"], "DAILY_TOKEN_BUDGET_EXCEEDED")

    def test_tavily_enabled_search_populates_findings_and_enforces_per_run_limit(self) -> None:
        tavily_requests: list[dict] = []

        def mock_tavily_handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url, httpx.URL("https://api.tavily.com/search"))
            self.assertEqual(request.headers.get("Authorization"), "Bearer tvly-test-key")
            body = json.loads(request.content.decode("utf-8"))
            self.assertEqual(body["search_depth"], "basic")
            self.assertFalse(body["include_answer"])
            self.assertFalse(body["include_images"])
            self.assertFalse(body["include_raw_content"])
            tavily_requests.append(body)
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "SQLite WAL Concurrency Docs",
                            "url": "https://sqlite.org/wal.html",
                            "content": "WAL mode allows concurrent readers with one writer.",
                            "score": 0.95,
                        }
                    ]
                },
            )

        search_settings = Settings(
            web_search_enabled=True,
            tavily_api_key="tvly-test-key",
            web_search_max_queries_per_run=2,
            web_search_max_results=3,
        )
        tavily_service = TavilySearchService(
            settings=search_settings,
            transport=httpx.MockTransport(mock_tavily_handler),
        )
        app.dependency_overrides[get_web_search_service] = lambda: tavily_service

        def groq_handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                return _fake_completion(_proposal_payload(f"Prop-{idx}", "summary"))
            if schema == "research_query_plan":
                if len(tavily_requests) == 0:
                    return _fake_completion(
                        {"queries": ["SQLite WAL concurrency", "SQLite write throughput"]}
                    )
                return _fake_completion({"queries": ["Third query should not run"]})
            if schema == "research_output":
                if "UNAVAILABLE" in call["messages"][0]["content"]:
                    return _fake_completion(
                        _research_payload(
                            search_status="unavailable",
                            search_status_note="Per-run limit reached.",
                            findings=[],
                            claims=["Remaining unverified claim"],
                        )
                    )
                return _fake_completion(
                    _research_payload(
                        search_status="used",
                        search_status_note="Executed search.",
                        findings=[
                            {
                                "claim": "SQLite WAL supports concurrent reads with a single writer",
                                "source_title": "SQLite WAL Concurrency Docs",
                                "source_url": "https://sqlite.org/wal.html",
                                "source_excerpt": "WAL mode allows concurrent readers with one writer.",
                                "relevance": "Directly supports read/write concurrency claim.",
                            }
                        ],
                        claims=["Exact peak write QPS on target hardware"],
                    )
                )
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                recommend = idx < 8
                return _fake_completion(
                    _judge_payload(recommend_appeal=recommend, rationale="Evaluate round.")
                )
            if schema == "appeal_output":
                return _fake_completion(
                    {
                        "revised_proposal": _proposal_payload("Revised", "Updated"),
                        "rebuttals": [
                            {
                                "target_issue_id": "R1-I1",
                                "change_or_evidence": "Confirmed WAL behavior",
                                "source_urls": ["https://sqlite.org/wal.html"],
                            }
                        ],
                    }
                )
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(groq_handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        with patch("app.services.workflow.get_settings", return_value=search_settings):
            session_id = self._create_session()
            run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)
        data = run_resp.json()

        # Max queries per run was 2: Round 1 used 2, Round 2 made 0 Tavily calls!
        self.assertEqual(len(tavily_requests), 2)
        turns = data["session"]["turns"]
        r1_research = turns[2]["payload"]
        r2_research = turns[7]["payload"]
        self.assertEqual(r1_research["search_status"], "used")
        self.assertEqual(len(r1_research["findings"]), 1)
        self.assertEqual(
            r1_research["findings"][0]["source_url"], "https://sqlite.org/wal.html"
        )
        # Round 2 hit per-run search limit and marked search unavailable without failing debate
        self.assertEqual(r2_research["search_status"], "unavailable")
        self.assertIn("limit", r2_research["search_status_note"].lower())

    def test_tavily_quota_exhausted_stops_searches_and_keeps_debate_running(self) -> None:
        tavily_calls = 0

        def mock_tavily_handler(request: httpx.Request) -> httpx.Response:
            nonlocal tavily_calls
            tavily_calls += 1
            return httpx.Response(
                432,
                json={"detail": {"error": "This request exceeds your plan's set usage limit."}},
            )

        search_settings = Settings(
            web_search_enabled=True,
            tavily_api_key="tvly-secret-key-123",
            web_search_max_queries_per_run=3,
        )
        tavily_service = TavilySearchService(
            settings=search_settings,
            transport=httpx.MockTransport(mock_tavily_handler),
        )
        app.dependency_overrides[get_web_search_service] = lambda: tavily_service

        def groq_handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                return _fake_completion(_proposal_payload(f"Prop-{idx}", "summary"))
            if schema == "research_query_plan":
                return _fake_completion({"queries": ["Query A", "Query B"]})
            if schema == "research_output":
                return _fake_completion(
                    _research_payload(
                        search_status="unavailable",
                        search_status_note="Quota exhausted",
                        findings=[],
                    )
                )
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                recommend = idx < 8
                return _fake_completion(
                    _judge_payload(recommend_appeal=recommend, rationale="Check.")
                )
            if schema == "appeal_output":
                return _fake_completion(_appeal_payload("Revised", "R1-I1"))
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(groq_handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        with patch("app.services.workflow.get_settings", return_value=search_settings):
            session_id = self._create_session()
            run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)
        # 432 must NOT retry and must stop all subsequent Tavily calls in Round 1 and Round 2
        self.assertEqual(tavily_calls, 1)
        self.assertNotIn("tvly-secret-key-123", run_resp.text)

        turns = run_resp.json()["session"]["turns"]
        self.assertEqual(turns[2]["payload"]["search_status"], "unavailable")
        self.assertIn("quota", turns[2]["payload"]["search_status_note"].lower())
        self.assertEqual(turns[7]["payload"]["search_status"], "unavailable")
        self.assertEqual(run_resp.json()["session"]["status"], "AWAITING_CONFIRMATION")

    def test_ungrounded_research_url_is_rejected_and_preserves_turns(self) -> None:
        def mock_tavily_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Real Result",
                            "url": "https://docs.python.org/3/",
                            "content": "Python docs",
                        }
                    ]
                },
            )

        search_settings = Settings(
            web_search_enabled=True,
            tavily_api_key="tvly-test-key",
            web_search_max_queries_per_run=2,
        )
        tavily_service = TavilySearchService(
            settings=search_settings,
            transport=httpx.MockTransport(mock_tavily_handler),
        )
        app.dependency_overrides[get_web_search_service] = lambda: tavily_service

        def groq_handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                return _fake_completion(_proposal_payload(f"Prop-{idx}", "summary"))
            if schema == "research_query_plan":
                return _fake_completion({"queries": ["Python docs"]})
            if schema == "research_output":
                return _fake_completion(
                    _research_payload(
                        search_status="used",
                        search_status_note="Used",
                        findings=[
                            {
                                "claim": "Invented claim",
                                "source_title": "Hallucinated",
                                "source_url": "https://invented.example.com/not-in-tavily",
                                "source_excerpt": "Fake",
                                "relevance": "High",
                            }
                        ],
                    )
                )
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(groq_handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        with patch("app.services.workflow.get_settings", return_value=search_settings):
            session_id = self._create_session()
            run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 502)
        self.assertEqual(
            run_resp.json()["detail"]["error_code"], "UNGROUNDED_RESEARCH_CITATION"
        )
        get_data = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(get_data["status"], "FAILED")
        self.assertEqual(len(get_data["turns"]), 3)


class TavilySearchServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_and_unconfigured_make_no_http_calls(self) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={"results": []})

        disabled = TavilySearchService(
            settings=Settings(web_search_enabled=False, tavily_api_key="tvly-x"),
            transport=httpx.MockTransport(handler),
        )
        resp1 = await disabled.search("test")
        self.assertFalse(resp1.available)
        self.assertEqual(resp1.error_code, "SEARCH_DISABLED")
        self.assertTrue(resp1.stop_for_workflow)
        await disabled.close()

        unconfigured = TavilySearchService(
            settings=Settings(web_search_enabled=True, tavily_api_key=None),
            transport=httpx.MockTransport(handler),
        )
        resp2 = await unconfigured.search("test")
        self.assertFalse(resp2.available)
        self.assertEqual(resp2.error_code, "SEARCH_UNCONFIGURED")
        self.assertTrue(resp2.stop_for_workflow)
        await unconfigured.close()

        wrong_provider = TavilySearchService(
            settings=Settings(
                web_search_enabled=True,
                tavily_api_key="tvly-x",
                web_search_provider="brave",
            ),
            transport=httpx.MockTransport(handler),
        )
        resp3 = await wrong_provider.search("test")
        self.assertFalse(resp3.available)
        self.assertEqual(resp3.error_code, "SEARCH_PROVIDER_UNSUPPORTED")
        await wrong_provider.close()

        self.assertEqual(calls, 0)

    async def test_retries_once_on_transient_503_and_timeout(self) -> None:
        attempts_503 = 0

        def handler_503(request: httpx.Request) -> httpx.Response:
            nonlocal attempts_503
            attempts_503 += 1
            if attempts_503 == 1:
                return httpx.Response(503, json={"error": "temporary"})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Recovered",
                            "url": "https://example.org/ok",
                            "content": "Snippet",
                        }
                    ]
                },
            )

        svc = TavilySearchService(
            settings=Settings(web_search_enabled=True, tavily_api_key="tvly-x"),
            transport=httpx.MockTransport(handler_503),
        )
        resp = await svc.search("query")
        self.assertTrue(resp.available)
        self.assertEqual(attempts_503, 2)
        self.assertEqual(len(resp.results), 1)
        await svc.close()

        timeout_attempts = 0

        def handler_timeout(request: httpx.Request) -> httpx.Response:
            nonlocal timeout_attempts
            timeout_attempts += 1
            raise httpx.ReadTimeout("timed out", request=request)

        timeout_svc = TavilySearchService(
            settings=Settings(web_search_enabled=True, tavily_api_key="tvly-x"),
            transport=httpx.MockTransport(handler_timeout),
        )
        timeout_resp = await timeout_svc.search("query")
        self.assertFalse(timeout_resp.available)
        self.assertEqual(timeout_attempts, 2)
        self.assertEqual(timeout_resp.error_code, "SEARCH_TIMEOUT")
        await timeout_svc.close()

    async def test_never_retries_auth_rate_limit_or_malformed(self) -> None:
        for status_code, expected_code in (
            (401, "SEARCH_AUTH_ERROR"),
            (429, "SEARCH_RATE_LIMITED"),
            (433, "SEARCH_QUOTA_EXHAUSTED"),
        ):
            attempts = 0

            def handler(request: httpx.Request, sc=status_code) -> httpx.Response:
                nonlocal attempts
                attempts += 1
                return httpx.Response(sc, json={"detail": "error"})

            svc = TavilySearchService(
                settings=Settings(web_search_enabled=True, tavily_api_key="tvly-x"),
                transport=httpx.MockTransport(handler),
            )
            resp = await svc.search("query")
            self.assertFalse(resp.available)
            self.assertEqual(attempts, 1)
            self.assertEqual(resp.error_code, expected_code)
            self.assertTrue(resp.stop_for_workflow)
            await svc.close()

        malformed_attempts = 0

        def bad_json_handler(request: httpx.Request) -> httpx.Response:
            nonlocal malformed_attempts
            malformed_attempts += 1
            return httpx.Response(200, content=b"{not-json")

        malformed_svc = TavilySearchService(
            settings=Settings(web_search_enabled=True, tavily_api_key="tvly-x"),
            transport=httpx.MockTransport(bad_json_handler),
        )
        malformed_resp = await malformed_svc.search("query")
        self.assertFalse(malformed_resp.available)
        self.assertEqual(malformed_attempts, 1)
        self.assertEqual(malformed_resp.error_code, "SEARCH_MALFORMED_RESPONSE")
        await malformed_svc.close()


class StructuredOutputLimitTests(unittest.IsolatedAsyncioTestCase):
    """Offline checks for reasoning effort and the truncation 400 handling."""

    @staticmethod
    def _critic_messages() -> list[dict[str, str]]:
        return [{"role": "user", "content": "critique"}]

    async def _run_critic(self, svc: GroqService, tokens: int = 3000):
        return await svc.run_structured(
            messages=self._critic_messages(),
            response_model=CritiqueOutput,
            schema_name="critique_output",
            max_completion_tokens=tokens,
        )

    async def test_structured_calls_request_low_reasoning_effort(self) -> None:
        sent: list[dict] = []
        outcomes = [
            _make_api_status_error(groq.InternalServerError, 503, "model overloaded"),
            _fake_completion(_critique_payload(1), model="openai/gpt-oss-20b"),
        ]

        class _Completions:
            async def create(self, **kwargs):
                sent.append(kwargs)
                outcome = outcomes.pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        svc = GroqService()
        fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))
        svc._get_client = lambda: fake_client  # no API key / network needed

        result = await self._run_critic(svc)

        # primary (503, transient -> fallback eligible) then fallback model
        self.assertEqual(
            [c["model"] for c in sent], ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
        )
        self.assertTrue(result.used_fallback)
        for call in sent:
            self.assertEqual(call["reasoning_effort"], "low")
            self.assertEqual(call["max_completion_tokens"], 3000)
            self.assertEqual(call["response_format"]["type"], "json_schema")
            self.assertTrue(call["response_format"]["json_schema"]["strict"])

        # Models that do not accept the parameter never receive it.
        sent.clear()
        outcomes.append(_fake_completion(_critique_payload(1)))
        await svc.complete_structured(
            model="llama-3.3-70b-versatile",
            messages=self._critic_messages(),
            schema_name="critique_output",
            schema=CritiqueOutput.model_json_schema(),
            max_completion_tokens=500,
        )
        self.assertNotIn("reasoning_effort", sent[0])

    async def test_truncation_400_retries_once_on_primary_with_larger_limit(self) -> None:
        def handler(call, idx):
            if idx == 1:
                raise _make_truncation_error()
            return _fake_completion(_critique_payload(1))

        svc = StubGroqService(handler)
        result = await self._run_critic(svc, tokens=3000)

        self.assertEqual(result.parsed.overall_notes, "Round 1 critique notes.")
        self.assertFalse(result.used_fallback)
        self.assertEqual(
            [(c["model"], c["max_completion_tokens"]) for c in svc.calls],
            [
                ("openai/gpt-oss-120b", 3000),
                ("openai/gpt-oss-120b", TRUNCATION_RETRY_TOKEN_CAP),
            ],
        )

    async def test_repeated_truncation_fails_cleanly_without_fallback_or_leak(self) -> None:
        def handler(call, idx):
            raise _make_truncation_error()

        svc = StubGroqService(handler)
        with self.assertRaises(ModelExecutionError) as ctx:
            await self._run_critic(svc, tokens=3000)

        # Exactly one retry, never the fallback model.
        self.assertEqual(len(svc.calls), 2)
        self.assertEqual({c["model"] for c in svc.calls}, {"openai/gpt-oss-120b"})
        err = ctx.exception
        self.assertEqual(err.error_code, "MODEL_OUTPUT_TRUNCATED")
        self.assertEqual(err.http_status, 502)
        self.assertEqual(err.model_id, "openai/gpt-oss-120b")
        self.assertNotIn("LEAK-CANARY", err.message)
        self.assertNotIn("failed_generation", err.message)

    async def test_truncation_not_retried_at_cap_and_other_400s_never_retried(self) -> None:
        def always_truncated(call, idx):
            raise _make_truncation_error()

        svc = StubGroqService(always_truncated)
        with self.assertRaises(ModelExecutionError) as ctx:
            await self._run_critic(svc, tokens=TRUNCATION_RETRY_TOKEN_CAP)
        self.assertEqual(len(svc.calls), 1)
        self.assertEqual(ctx.exception.error_code, "MODEL_OUTPUT_TRUNCATED")

        def bad_request(call, idx):
            raise _make_api_status_error(
                groq.BadRequestError, 400, "Invalid JSON schema supplied"
            )

        other = StubGroqService(bad_request)
        with self.assertRaises(ModelExecutionError) as other_ctx:
            await self._run_critic(other, tokens=3000)
        self.assertEqual(len(other.calls), 1)
        self.assertEqual(other_ctx.exception.error_code, "MODEL_API_ERROR_400")

    def test_truncation_400_is_detected_and_never_fallback_eligible(self) -> None:
        truncation = _make_truncation_error()
        self.assertTrue(is_output_truncation_error(truncation))
        self.assertFalse(is_fallback_eligible(truncation))

        unrelated = _make_api_status_error(groq.BadRequestError, 400, "Invalid request")
        self.assertFalse(is_output_truncation_error(unrelated))
        # Same wording on a non-400 status is not treated as truncation.
        wrong_status = _make_api_status_error(
            groq.InternalServerError, 500, TRUNCATION_MESSAGE
        )
        self.assertFalse(is_output_truncation_error(wrong_status))
        self.assertFalse(is_output_truncation_error(ValueError(TRUNCATION_MESSAGE)))

    def test_critic_limit_and_prompt_ask_for_concise_output(self) -> None:
        self.assertGreaterEqual(CRITIC_MAX_COMPLETION_TOKENS, 3000)
        self.assertLess(CRITIC_MAX_COMPLETION_TOKENS, TRUNCATION_RETRY_TOKEN_CAP)

        messages = build_critique_messages(
            title="T",
            problem="P",
            constraints=["C"],
            round_number=2,
            round_limit=3,
            strategist_proposal=ProposalOutput(**_proposal_payload("S", "s")),
            innovator_proposal=ProposalOutput(**_proposal_payload("I", "i")),
            research_output=ResearchOutput(**_research_payload()),
        )
        system = messages[0]["content"]
        self.assertIn("at most 3 issues per proposal", system)
        self.assertIn("overall_notes", system)
        self.assertIn("Round: 2", messages[1]["content"])  # existing test contract


class FrontendReadinessTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_readiness.db"
        self.engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(
            bind=self.engine, autoflush=False, autocommit=False
        )

        def override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        disabled_search = TavilySearchService(
            settings=Settings(web_search_enabled=False, tavily_api_key=None)
        )
        app.dependency_overrides[get_web_search_service] = lambda: disabled_search
        self.progress_hub = SessionProgressHub()
        app.state.progress_hub = self.progress_hub
        app.dependency_overrides[get_progress_hub] = lambda: self.progress_hub
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()

    def _create_session(self) -> str:
        resp = self.client.post(
            "/api/sessions",
            json={
                "title": "Frontend Readiness Test",
                "problem": "Ensure reliable progress, resume, and CORS.",
                "active_constraints": ["Local dev only"],
            },
        )
        self.assertEqual(resp.status_code, 201)
        return resp.json()["id"]

    @contextlib.contextmanager
    def _live_client(self):
        """TestClient that keeps WebSocket and HTTP requests on ONE event loop.

        A bare TestClient gives each WebSocket and each HTTP request its own
        loop/thread, so ProgressHub.publish() would write to the socket's
        anyio stream from a foreign loop and the receiver is never woken
        (the test then blocks forever). Entering the client as a context
        manager shares a single portal, like uvicorn does in production.
        The lifespan engine is pointed at the temp DB, and the hub is reset
        afterwards because the lifespan installs its own.
        """
        with patch("app.main.engine", self.engine), TestClient(app) as live:
            app.state.progress_hub = self.progress_hub
            yield live

    @staticmethod
    def _drain_until(ws, wanted: set[str], *, cap: int = 100) -> list[dict]:
        events: list[dict] = []
        for _ in range(cap):
            evt = ws.receive_json()
            events.append(evt)
            if evt["type"] in wanted:
                return events
        raise AssertionError(f"None of {wanted} seen in {cap} events: {events[-3:]}")

    @staticmethod
    def _happy_handler(call, idx):
        """Single-round debate (no appeal) plus synthesis, for route tests."""
        schema = call["schema_name"]
        if schema == "proposal_output":
            role = "strategist" if idx == 1 else "innovator"
            return _fake_completion(_proposal_payload(f"{role}-R1", "ok"))
        if schema == "research_output":
            return _fake_completion(_research_payload())
        if schema == "critique_output":
            return _fake_completion(_critique_payload(1))
        if schema == "judge_output":
            return _fake_completion(
                _judge_payload(recommend_appeal=False, rationale="Done.")
            )
        if schema == "synthesis_contribution":
            sys_msg = call["messages"][0]["content"].lower()
            role = next(
                r
                for r in ("strategist", "innovator", "researcher", "critic", "judge")
                if f"you are the {r}" in sys_msg
            )
            return _fake_completion(_synthesis_payload(role))
        raise AssertionError(f"Unexpected schema: {schema}")

    def test_cors_settings_allow_local_and_reject_wildcard(self) -> None:
        with self.assertRaises(ValueError):
            Settings(cors_origins="*")

        parsed = Settings(cors_origins="http://localhost:5173, http://127.0.0.1:4173/")
        self.assertEqual(
            parsed.cors_origins, ["http://localhost:5173", "http://127.0.0.1:4173"]
        )

        ok_resp = self.client.get(
            "/api/health",
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(
            ok_resp.headers.get("access-control-allow-origin"),
            "http://localhost:5173",
        )

        bad_resp = self.client.get(
            "/api/health",
            headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertIsNone(bad_resp.headers.get("access-control-allow-origin"))

    def test_websocket_origin_and_missing_session_checks(self) -> None:
        session_id = self._create_session()

        with self.assertRaises(WebSocketDisconnect) as ctx:
            with self.client.websocket_connect(
                f"/api/sessions/{session_id}/ws",
                headers={"Origin": "https://evil.example.com"},
            ):
                pass
        self.assertEqual(ctx.exception.code, 1008)

        with self.assertRaises(WebSocketDisconnect) as missing_ctx:
            with self.client.websocket_connect(
                "/api/sessions/does-not-exist/ws",
                headers={"Origin": "http://localhost:5173"},
            ):
                pass
        self.assertEqual(missing_ctx.exception.code, 4404)

        with self.client.websocket_connect(
            f"/api/sessions/{session_id}/ws",
            headers={"Origin": "http://localhost:5173"},
        ) as ws:
            snapshot = ws.receive_json()
            self.assertEqual(snapshot["type"], "session_snapshot")
            self.assertEqual(snapshot["session_id"], session_id)
            self.assertEqual(snapshot["status"], "READY")

    def test_websocket_streams_live_progress_without_leaking_secrets_or_prompts(self) -> None:
        def handler(call, idx):
            schema = call["schema_name"]
            if schema == "proposal_output":
                role = "strategist" if idx == 1 else "innovator"
                return _fake_completion(_proposal_payload(f"{role}-R1", "summary"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                return _fake_completion(
                    _judge_payload(recommend_appeal=False, rationale="Ready.")
                )
            if schema == "synthesis_contribution":
                sys_msg = call["messages"][0]["content"].lower()
                role = next(
                    r
                    for r in ("strategist", "innovator", "researcher", "critic", "judge")
                    if f"you are the {r}" in sys_msg
                )
                return _fake_completion(_synthesis_payload(role))
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        received_events: list[dict] = []

        with self._live_client() as live, live.websocket_connect(
            f"/api/sessions/{session_id}/ws",
            headers={"Origin": "http://localhost:5173"},
        ) as ws:
            received_events.append(ws.receive_json())

            r1 = live.post(f"/api/sessions/{session_id}/run")
            self.assertEqual(r1.status_code, 200)
            r2 = live.post(
                f"/api/sessions/{session_id}/confirm", json={"confirm": True}
            )
            self.assertEqual(r2.status_code, 200)

            # Events were pushed to the socket while the requests ran.
            received_events.extend(self._drain_until(ws, {"completed", "failed"}))

        event_types = [e["type"] for e in received_events]
        self.assertEqual(event_types[0], "session_snapshot")
        self.assertIn("round_started", event_types)
        self.assertIn("agent_started", event_types)
        self.assertIn("agent_completed", event_types)
        self.assertIn("awaiting_confirmation", event_types)
        self.assertIn("synthesis_started", event_types)
        self.assertEqual(event_types[-1], "completed")

        awaiting_evt = next(
            e for e in received_events if e["type"] == "awaiting_confirmation"
        )
        self.assertEqual(
            awaiting_evt["confirmation_question"], "Ready for final synthesis?"
        )

        # Ensure prompts, hidden reasoning, and API keys never appear in WS events
        serialized = json.dumps(received_events)
        self.assertNotIn("Ensure reliable progress, resume, and CORS.", serialized)
        self.assertNotIn("gsk_", serialized)
        self.assertNotIn("tvly-", serialized)
        self.assertNotIn("payload", serialized)

    def test_duplicate_concurrent_run_rejected_with_409(self) -> None:
        session_id = self._create_session()
        self.assertTrue(self.progress_hub.try_acquire_run(session_id))
        try:
            dup_run = self.client.post(f"/api/sessions/{session_id}/run")
            self.assertEqual(dup_run.status_code, 409)
            self.assertIn("already in progress", dup_run.json()["detail"].lower())

            dup_resume = self.client.post(f"/api/sessions/{session_id}/resume")
            self.assertEqual(dup_resume.status_code, 409)

            dup_confirm = self.client.post(
                f"/api/sessions/{session_id}/confirm", json={"confirm": True}
            )
            self.assertEqual(dup_confirm.status_code, 409)
        finally:
            self.progress_hub.release_run(session_id)

    def test_resume_debate_from_last_completed_step_without_repeating_turns(self) -> None:
        fail_once = True

        def handler(call, idx):
            nonlocal fail_once
            schema = call["schema_name"]
            if schema == "proposal_output":
                role = "strategist" if idx == 1 else "innovator"
                return _fake_completion(_proposal_payload(f"{role}-R1", "ok"))
            if schema == "appeal_output":
                role = "strategist" if "Strategist" in call["messages"][0]["content"] else "innovator"
                return _fake_completion(_appeal_payload(f"{role}-R2", "R1-I1"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                # Succeed in Round 1, fail once in Round 2
                if "Round: 2" in call["messages"][1]["content"] and fail_once:
                    fail_once = False
                    raise _make_api_status_error(
                        groq.RateLimitError, 429, "Quota limit hit"
                    )
                round_num = 2 if "Round: 2" in call["messages"][1]["content"] else 1
                return _fake_completion(_critique_payload(round_num))
            if schema == "judge_output":
                recommend = "Round: 1" in call["messages"][1]["content"]
                return _fake_completion(
                    _judge_payload(
                        recommend_appeal=recommend,
                        rationale="Appeal once then conclude.",
                    )
                )
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 429)
        # Round 1 (5 calls) + Round 2 strategist, innovator, researcher (3) + failed critic (1) = 9
        self.assertEqual(len(stub.calls), 9)

        failed_session = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(failed_session["status"], "FAILED")
        self.assertEqual(failed_session["error_code"], "MODEL_RATE_LIMIT_OR_QUOTA")
        self.assertIsNotNone(failed_session["error_message"])
        self.assertEqual(len(failed_session["turns"]), 9)

        # Resume must execute ONLY Round 2 critic + Round 2 judge (2 calls, not 10!)
        resume_resp = self.client.post(f"/api/sessions/{session_id}/resume")
        self.assertEqual(resume_resp.status_code, 200)
        resume_data = resume_resp.json()

        self.assertEqual(len(stub.calls), 11)
        self.assertEqual(resume_data["resumed_phase"], "debate")
        self.assertEqual(resume_data["rounds_completed"], 2)
        self.assertTrue(resume_data["requires_confirmation"])
        self.assertEqual(
            resume_data["confirmation_question"], "Ready for final synthesis?"
        )
        self.assertEqual(resume_data["session"]["status"], "AWAITING_CONFIRMATION")
        completed_turns = [
            t for t in resume_data["session"]["turns"] if t["status"] == "COMPLETED"
        ]
        self.assertEqual(len(completed_turns), 10)

        # Cannot resume when not FAILED
        second_resume = self.client.post(f"/api/sessions/{session_id}/resume")
        self.assertEqual(second_resume.status_code, 409)

    def test_resume_synthesis_skips_already_saved_role_contributions(self) -> None:
        fail_researcher_synthesis = True

        def handler(call, idx):
            nonlocal fail_researcher_synthesis
            schema = call["schema_name"]
            if schema == "proposal_output":
                role = "strategist" if idx == 1 else "innovator"
                return _fake_completion(_proposal_payload(f"{role}-R1", "ok"))
            if schema == "research_output":
                return _fake_completion(_research_payload())
            if schema == "critique_output":
                return _fake_completion(_critique_payload(1))
            if schema == "judge_output":
                return _fake_completion(
                    _judge_payload(recommend_appeal=False, rationale="Done.")
                )
            if schema == "synthesis_contribution":
                sys_msg = call["messages"][0]["content"].lower()
                role = next(
                    r
                    for r in ("strategist", "innovator", "researcher", "critic", "judge")
                    if f"you are the {r}" in sys_msg
                )
                if role == "researcher" and fail_researcher_synthesis:
                    fail_researcher_synthesis = False
                    raise _make_api_status_error(
                        groq.RateLimitError, 429, "Quota exhausted"
                    )
                return _fake_completion(_synthesis_payload(role))
            raise AssertionError(f"Unexpected schema: {schema}")

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        self.assertEqual(
            self.client.post(f"/api/sessions/{session_id}/run").status_code, 200
        )
        confirm_resp = self.client.post(
            f"/api/sessions/{session_id}/confirm", json={"confirm": True}
        )
        self.assertEqual(confirm_resp.status_code, 429)
        # 5 debate + 2 completed synthesis (strategist, innovator) + 1 failed researcher = 8
        self.assertEqual(len(stub.calls), 8)

        resume_resp = self.client.post(f"/api/sessions/{session_id}/resume")
        self.assertEqual(resume_resp.status_code, 200)
        resume_data = resume_resp.json()

        # Only researcher, critic, judge synthesis should run on resume (+3 = 11 total)
        self.assertEqual(len(stub.calls), 11)
        self.assertEqual(resume_data["resumed_phase"], "synthesis")
        self.assertEqual(resume_data["session"]["status"], "COMPLETED")
        self.assertFalse(resume_data["requires_confirmation"])
        self.assertIsNotNone(resume_data["final_synthesis"])
        self.assertEqual(
            [
                c["agent_role"]
                for c in resume_data["final_synthesis"]["role_contributions"]
            ],
            ["strategist", "innovator", "researcher", "critic", "judge"],
        )


    def test_cors_preflight_allows_configured_origin_only(self) -> None:
        ok = self.client.options(
            "/api/sessions",
            headers={
                "Origin": "http://127.0.0.1:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(
            ok.headers.get("access-control-allow-origin"), "http://127.0.0.1:3000"
        )
        self.assertIn("POST", ok.headers.get("access-control-allow-methods", ""))

        bad = self.client.options(
            "/api/sessions",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIsNone(bad.headers.get("access-control-allow-origin"))

    def test_cors_origins_parsed_from_environment_variable(self) -> None:
        cases = {
            "http://localhost:5173, http://127.0.0.1:5173/": [
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ],
            '["http://localhost:3000/", "http://localhost:5173"]': [
                "http://localhost:3000",
                "http://localhost:5173",
            ],
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw), patch.dict(os.environ, {"CORS_ORIGINS": raw}):
                self.assertEqual(Settings(_env_file=None).cors_origins, expected)

        with patch.dict(os.environ, {"CORS_ORIGINS": "http://a.test,*"}):
            with self.assertRaises(ValueError):
                Settings(_env_file=None)

    def test_workflow_routes_return_404_for_unknown_session(self) -> None:
        stub = StubGroqService(self._happy_handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        missing = "00000000-0000-0000-0000-000000000000"
        self.assertEqual(self.client.get(f"/api/sessions/{missing}").status_code, 404)
        self.assertEqual(
            self.client.post(f"/api/sessions/{missing}/run").status_code, 404
        )
        self.assertEqual(
            self.client.post(f"/api/sessions/{missing}/resume").status_code, 404
        )
        for confirm in (True, False):
            resp = self.client.post(
                f"/api/sessions/{missing}/confirm", json={"confirm": confirm}
            )
            self.assertEqual(resp.status_code, 404)

        self.assertEqual(stub.calls, [])
        self.assertFalse(self.progress_hub.is_run_active(missing))

    def test_run_only_from_ready_and_run_lock_is_always_released(self) -> None:
        stub = StubGroqService(self._happy_handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        first = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["session"]["status"], "AWAITING_CONFIRMATION")
        self.assertEqual(
            first.json()["confirmation_question"], "Ready for final synthesis?"
        )
        self.assertFalse(self.progress_hub.is_run_active(session_id))

        calls_after_first = len(stub.calls)
        second = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(second.status_code, 409)
        self.assertIn("cannot be run", second.json()["detail"].lower())
        self.assertEqual(len(stub.calls), calls_after_first)
        self.assertFalse(self.progress_hub.is_run_active(session_id))

        # Synthesis is only allowed from AWAITING_CONFIRMATION.
        fresh_id = self._create_session()
        early = self.client.post(
            f"/api/sessions/{fresh_id}/confirm", json={"confirm": True}
        )
        self.assertEqual(early.status_code, 409)
        self.assertFalse(self.progress_hub.is_run_active(fresh_id))

    def test_confirm_false_ends_early_streams_event_and_blocks_resume(self) -> None:
        stub = StubGroqService(self._happy_handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        with self._live_client() as live, live.websocket_connect(
            f"/api/sessions/{session_id}/ws",
            headers={"Origin": "http://localhost:5173"},
        ) as ws:
            self.assertEqual(ws.receive_json()["type"], "session_snapshot")
            self.assertEqual(
                live.post(f"/api/sessions/{session_id}/run").status_code, 200
            )
            self._drain_until(ws, {"awaiting_confirmation"})

            ended = live.post(
                f"/api/sessions/{session_id}/confirm", json={"confirm": False}
            )
            self.assertEqual(ended.status_code, 200)
            body = ended.json()
            self.assertFalse(body["synthesized"])
            self.assertIsNone(body["final_synthesis"])
            self.assertEqual(body["session"]["status"], "ENDED_EARLY")

            events = self._drain_until(ws, {"ended_early"})
            self.assertEqual(events[-1]["status"], "ENDED_EARLY")

            # ENDED_EARLY is terminal: no resume, no synthesis, turns preserved.
            self.assertEqual(
                live.post(f"/api/sessions/{session_id}/resume").status_code, 409
            )
            self.assertEqual(
                live.post(
                    f"/api/sessions/{session_id}/confirm", json={"confirm": True}
                ).status_code,
                409,
            )

        turns = self.client.get(f"/api/sessions/{session_id}").json()["turns"]
        self.assertEqual(len(turns), 5)
        self.assertTrue(all(t["step_name"] != "synthesis" for t in turns))
        self.assertEqual(len(stub.calls), 5)

    def test_failed_step_streams_failed_event_then_resume_streams_completion(
        self,
    ) -> None:
        fail_once = True

        def handler(call, idx):
            nonlocal fail_once
            if call["schema_name"] == "critique_output" and fail_once:
                fail_once = False
                raise _make_api_status_error(
                    groq.RateLimitError,
                    429,
                    "Quota exhausted for key gsk_SECRETSECRET123",
                )
            return self._happy_handler(call, idx)

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        with self._live_client() as live, live.websocket_connect(
            f"/api/sessions/{session_id}/ws",
            headers={"Origin": "http://localhost:5173"},
        ) as ws:
            self.assertEqual(ws.receive_json()["type"], "session_snapshot")

            failed_run = live.post(f"/api/sessions/{session_id}/run")
            self.assertEqual(failed_run.status_code, 429)
            self.assertFalse(self.progress_hub.is_run_active(session_id))

            failed_events = self._drain_until(ws, {"failed"})
            failed_evt = failed_events[-1]
            self.assertEqual(failed_evt["status"], "FAILED")
            self.assertEqual(failed_evt["error_code"], "MODEL_RATE_LIMIT_OR_QUOTA")
            self.assertEqual(failed_evt["agent_role"], "critic")
            self.assertEqual(failed_evt["step_name"], "critique")
            self.assertNotIn("gsk_SECRETSECRET123", json.dumps(failed_events))

            # Only the critic and judge may run again: 3 earlier turns are kept.
            calls_before_resume = len(stub.calls)
            resumed = live.post(f"/api/sessions/{session_id}/resume")
            self.assertEqual(resumed.status_code, 200)
            self.assertEqual(len(stub.calls) - calls_before_resume, 2)
            self.assertEqual(resumed.json()["resumed_phase"], "debate")
            self.assertEqual(
                resumed.json()["session"]["status"], "AWAITING_CONFIRMATION"
            )

            resume_events = self._drain_until(ws, {"awaiting_confirmation"})
            self.assertEqual(
                resume_events[-1]["confirmation_question"],
                "Ready for final synthesis?",
            )
            started = [
                (e["agent_role"], e["step_name"])
                for e in resume_events
                if e["type"] == "agent_started"
            ]
            self.assertEqual(started, [("critic", "critique"), ("judge", "judge")])

        final = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertIsNone(final["error_code"])
        completed = [t for t in final["turns"] if t["status"] == "COMPLETED"]
        self.assertEqual(len(completed), 5)


    def test_critic_truncation_fails_session_then_resume_runs_only_critic_and_judge(
        self,
    ) -> None:
        truncations_left = 2  # initial attempt AND its single retry both truncate

        def handler(call, idx):
            nonlocal truncations_left
            if call["schema_name"] == "critique_output" and truncations_left > 0:
                truncations_left -= 1
                raise _make_truncation_error()
            return self._happy_handler(call, idx)

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 502)
        self.assertEqual(run_resp.json()["detail"]["error_code"], "MODEL_OUTPUT_TRUNCATED")
        self.assertNotIn("LEAK-CANARY", run_resp.text)

        # strategist, innovator, researcher + critic attempt + critic retry
        self.assertEqual(len(stub.calls), 5)
        critic_calls = [c for c in stub.calls if c["schema_name"] == "critique_output"]
        self.assertEqual(
            [c["max_completion_tokens"] for c in critic_calls],
            [CRITIC_MAX_COMPLETION_TOKENS, TRUNCATION_RETRY_TOKEN_CAP],
        )
        # Primary model only: the 400 must never reach the fallback model.
        self.assertEqual({c["model"] for c in stub.calls}, {"openai/gpt-oss-120b"})
        self.assertFalse(self.progress_hub.is_run_active(session_id))

        failed = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(failed["status"], "FAILED")
        self.assertEqual(failed["error_code"], "MODEL_OUTPUT_TRUNCATED")
        self.assertNotIn("LEAK-CANARY", json.dumps(failed))
        self.assertEqual(
            [(t["agent_role"], t["status"]) for t in failed["turns"]],
            [
                ("strategist", "COMPLETED"),
                ("innovator", "COMPLETED"),
                ("researcher", "COMPLETED"),
                ("critic", "FAILED"),
            ],
        )
        saved_before = [
            (t["sequence_number"], t["content"])
            for t in failed["turns"]
            if t["status"] == "COMPLETED"
        ]

        resume_resp = self.client.post(f"/api/sessions/{session_id}/resume")
        self.assertEqual(resume_resp.status_code, 200)
        resumed = resume_resp.json()
        self.assertEqual(resumed["resumed_phase"], "debate")
        self.assertEqual(resumed["session"]["status"], "AWAITING_CONFIRMATION")

        # Only the Critic (first attempt succeeds now) and the Judge ran again.
        new_calls = stub.calls[5:]
        self.assertEqual(
            [c["schema_name"] for c in new_calls], ["critique_output", "judge_output"]
        )
        self.assertEqual(new_calls[0]["max_completion_tokens"], CRITIC_MAX_COMPLETION_TOKENS)

        turns = resumed["session"]["turns"]
        # Earlier completed turns are untouched; the FAILED Critic turn is kept as history.
        for seq, content in saved_before:
            match = next(t for t in turns if t["sequence_number"] == seq)
            self.assertEqual(match["content"], content)
            self.assertEqual(match["status"], "COMPLETED")
        self.assertEqual(sum(t["status"] == "FAILED" for t in turns), 1)
        self.assertEqual(
            [t["agent_role"] for t in turns if t["status"] == "COMPLETED"],
            ["strategist", "innovator", "researcher", "critic", "judge"],
        )

    def test_critic_truncation_recovered_by_single_retry_keeps_run_going(self) -> None:
        truncated_once = False

        def handler(call, idx):
            nonlocal truncated_once
            if call["schema_name"] == "critique_output" and not truncated_once:
                truncated_once = True
                raise _make_truncation_error()
            return self._happy_handler(call, idx)

        stub = StubGroqService(handler)
        app.dependency_overrides[get_groq_service] = lambda: stub

        session_id = self._create_session()
        run_resp = self.client.post(f"/api/sessions/{session_id}/run")
        self.assertEqual(run_resp.status_code, 200)
        self.assertEqual(run_resp.json()["session"]["status"], "AWAITING_CONFIRMATION")

        # 5 agent steps + 1 retry of the Critic call; no failed turns recorded.
        self.assertEqual(len(stub.calls), 6)
        critic_calls = [c for c in stub.calls if c["schema_name"] == "critique_output"]
        self.assertEqual(
            [c["max_completion_tokens"] for c in critic_calls],
            [CRITIC_MAX_COMPLETION_TOKENS, TRUNCATION_RETRY_TOKEN_CAP],
        )
        turns = run_resp.json()["session"]["turns"]
        self.assertEqual(len(turns), 5)
        self.assertTrue(all(t["status"] == "COMPLETED" for t in turns))


if __name__ == "__main__":
    unittest.main()
