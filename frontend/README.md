# SYNAPSE Frontend

React + TypeScript + Vite frontend for the **SYNAPSE** multi-agent debate arena.

## Prerequisites

- Node.js 20+ and npm
- Running SYNAPSE FastAPI backend (default: `http://127.0.0.1:8000`)

## Configuration

Copy `.env.example` to `.env` if you want to customize the backend URL:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

WebSocket connections automatically derive `ws://` or `wss://` from `VITE_API_BASE_URL`.
No secrets are stored in frontend code.

## Running Locally

From `frontend/`:

```powershell
npm install
npm run dev
```

Default dev server URL: `http://127.0.0.1:5173` (allowed by backend `CORS_ORIGINS` by default).

## Production Build

```powershell
npm run build
```

Outputs static assets to `frontend/dist/`.
