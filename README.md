# Pharma Insights Agent

Local-first pharma insights workspace with a Deep Agents backend, terminal CLI, FastAPI server, and a React web UI.

## What This App Does
- Routes questions through a strict orchestrator + brand analyst model.
- Answers Dexavir and Nabinix analytics, schema, metadata, and data-access questions.
- Surfaces structured SQL previews, export artifacts, and chart candidates beside the answer.
- Runs locally on a MacBook first, with a path to self-hosted deployment later.

## Project Structure
```text
pharma_data_agent/
  AGENTS.md
  agent.py
  runtime.py
  server.py
  subagents/
    brands.yaml
    datasets.yaml
  tools/
    sql_tools.py
  skills/
    rx-dataset/SKILL.md
    veeva-call-dataset/SKILL.md
    digital-engagement-dataset/SKILL.md
    call-plan-dataset/SKILL.md
    finance-dataset/SKILL.md
    inventory-dataset/SKILL.md
    sales-analysis/SKILL.md
    veeva-crm-analysis/SKILL.md
    digital-engagement-analysis/SKILL.md
  scripts/
    generate_dummy_data.py
    build_sqlite.py
  data/
    raw/*.csv
    pharma_mvp.db
  web/
    src/
    package.json
```

## Setup

1. Create the Python environment and install dependencies:
```bash
cd "/Users/shyamvora/Documents/GitHub Repos/pharma_data_agent"
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e .
```

2. Configure environment variables:
```bash
cp .env.example .env
# add your API key(s)
```

3. Generate and load the dummy data:
```bash
python scripts/generate_dummy_data.py
python scripts/build_sqlite.py
```

4. Install the frontend dependencies:
```bash
cd web
npm install
cd ..
```

## Run The App Locally

### Terminal CLI
```bash
python agent.py --interactive
```

Optional CLI visibility modes:
```bash
python agent.py --interactive --visibility standard
python agent.py --interactive --visibility quiet
python agent.py --interactive --visibility debug
```

### Backend API
```bash
uvicorn server:app --reload --port 8000
```

### Web UI
```bash
cd web
npm run dev
```

Open `http://localhost:5173`.

## API Endpoints
- `GET /api/health`
- `POST /api/sessions`
- `POST /api/sessions/{session_id}/reset`
- `POST /api/sessions/{session_id}/turns/stream`

`turns/stream` returns server-sent events with:
- `turn_started`
- `status`
- `event`
- `artifact`
- `turn_completed`
- `turn_failed`

## Web UI Behavior
- Left rail: active prompts and new-chat reset
- Center: transcript and composer
- Right rail: results, charts, execution details, exports
- Uses structured artifacts from the backend rather than parsing markdown
- Preserves session id and transcript in browser local storage

## Delegation Architecture
- The orchestrator does not have SQL tools.
- The orchestrator does not load dataset or analysis skills.
- Analytics, schema, metadata, and data-access work are delegated to brand analysts.
- Cross-brand and brand-agnostic questions are decomposed across both brand analysts and synthesized.
- Dataset skills remain the primary schema source; schema tools are fallback-only.

## Notes
- Default DB path is `data/pharma_mvp.db`.
- Default model is `anthropic:claude-sonnet-4-5-20250929` unless `PHARMA_AGENT_MODEL` is set.
- SQL execution remains read-only (`SELECT`, `WITH`, `PRAGMA`, `EXPLAIN`).
- The web app expects the API at `http://localhost:8000` unless `VITE_API_BASE_URL` is set.
