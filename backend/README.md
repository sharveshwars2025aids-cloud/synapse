# SYNAPSE Backend Setup

## Prerequisites
- Python 3.13+ (or the existing virtual environment in `backend/`)
- Dependencies listed in `backend/requirements.txt`

## Environment Configuration
Copy `backend/.env.example` to `backend/.env` and configure the required values:

- `GROQ_API_KEY`: Required to execute LLM agent turns.
- `PRIMARY_MODEL` / `FALLBACK_MODEL`: Configured Groq models (defaults: `openai/gpt-oss-120b` and `openai/gpt-oss-20b`).
- `DAILY_TOKEN_BUDGET`: Daily token cap enforced across turns (default: `185000`).
- `MAX_ROUNDS`: Maximum debate rounds (capped at `3`).
- `CORS_ORIGINS`: Comma-separated list or JSON array of allowed local frontend origins (wildcard `*` is disallowed). Defaults to:
  `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000`

### Optional Tavily Web Search (Disabled by Default)
Web research is **disabled by default** (`WEB_SEARCH_ENABLED=false`) and does not require a key to run debates. When disabled or unconfigured, the Researcher marks web research as unavailable and marks evidence-needing claims as `[UNVERIFIED]`.

To enable live free-tier Tavily basic search:
1. Set `TAVILY_API_KEY=<your-tavily-key>` in `backend/.env` (never commit `.env` or expose keys in logs/responses).
2. Set `WEB_SEARCH_ENABLED=true`.
3. Optional conservative controls:
   - `WEB_SEARCH_PROVIDER=tavily` (only `tavily` is supported; no automatic provider switching)
   - `WEB_SEARCH_MAX_QUERIES_PER_RUN=3` (maximum `"basic"` searches per workflow run)
   - `WEB_SEARCH_MAX_RESULTS=3` (maximum results fetched per query)
   - `WEB_SEARCH_TIMEOUT_SECONDS=10.0`

Tavily requests always use `"search_depth": "basic"` (free-tier 1 credit per search) and stop searching for the remainder of a workflow run if Tavily reports exhausted quota/plan limits (`432`/`433`/`402`/`429`) or authentication failure (`401`/`403`).

### Structured Output Limits
- Agent calls send `reasoning_effort="low"` to `openai/gpt-oss-*` models, because reasoning tokens count against the completion-token limit.
- The Critic has a 3000-token completion limit and is prompted to keep its output short; other steps keep their existing limits.
- If Groq returns HTTP 400 `max completion tokens reached before generating a valid document`, the backend retries **once** on the primary model with a larger limit (up to 4096). The fallback model is never used for this error.
- If the retry is also cut off, the step is saved as a `FAILED` turn with `error_code: "MODEL_OUTPUT_TRUNCATED"` (HTTP `502`). Completed turns are kept; call `POST /api/sessions/{session_id}/resume` to continue from the failed step.

## Running Locally
From `backend/`:
```powershell
.\Scripts\uvicorn.exe app.main:app --reload
```
Default local server URL: `http://127.0.0.1:8000` (WebSocket base: `ws://127.0.0.1:8000`).

## HTTP and WebSocket API

### HTTP Endpoints
- `GET /api/health`: Health check (`{"status": "ok", "service": "synapse-api"}`).
- `POST /api/sessions`: Create a session (`title`, `problem`, `active_constraints`). Returns `SessionRead` (`201`).
- `GET /api/sessions`: List sessions (`list[SessionRead]`).
- `GET /api/sessions/{session_id}`: Get session details, persisted turns, `confirmation_question`, `final_synthesis`, and `error_code`/`error_message` if `FAILED`.
- `POST /api/sessions/{session_id}/run`: Run the debate rounds for a `READY` session until Judge concludes or `round_limit` (max 3) is reached. Returns `WorkflowRunResponse` with `confirmation_question: "Ready for final synthesis?"` and status `AWAITING_CONFIRMATION`. Returns `409` if already running or not `READY`.
- `POST /api/sessions/{session_id}/resume`: Resume a `FAILED` session from the last completed step (in debate or synthesis) without repeating already-saved `COMPLETED` turns. Returns `WorkflowResumeResponse`. Returns `409` if already running or not `FAILED`.
- `POST /api/sessions/{session_id}/confirm`: Submit `{"confirm": true | false}`.
  - `confirm: true` (from `AWAITING_CONFIRMATION`): Runs final synthesis across all five roles and marks session `COMPLETED`.
  - `confirm: false` (from `READY`, `AWAITING_CONFIRMATION`, or `FAILED`): Marks session `ENDED_EARLY` and preserves existing turns without synthesis.

### WebSocket Endpoint
- `WS /api/sessions/{session_id}/ws`: Streams live concise progress events for an existing session.
  - Checks `Origin` against `CORS_ORIGINS` (closes with `1008` if disallowed).
  - Closes with `4404` if the session does not exist.
  - Emits JSON events matching:
    ```json
    {
      "type": "session_snapshot | round_started | agent_started | agent_completed | awaiting_confirmation | synthesis_started | completed | ended_early | failed",
      "session_id": "uuid",
      "status": "READY | RUNNING | AWAITING_CONFIRMATION | SYNTHESIZING | COMPLETED | ENDED_EARLY | FAILED",
      "round_number": 1,
      "step_name": "proposal | appeal | research | critique | judge | synthesis | null",
      "agent_role": "strategist | innovator | researcher | critic | judge | null",
      "sequence_number": 1,
      "message": "Concise status message",
      "error_code": null,
      "confirmation_question": null,
      "timestamp": "2026-12-02T07:00:00+00:00"
    }
    ```
  - Never includes prompts, API keys, hidden reasoning, or full internal context.

## Running Tests
From the repository root:
```powershell
backend\Scripts\python.exe -m unittest discover -s backend\tests -v
```
