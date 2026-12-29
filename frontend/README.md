# CareVoice OpsPilot — Streaming Chat Frontend (Day 20)

Next.js App Router chat interface streaming grounded RAG responses from FastAPI `POST /ask?stream=true` with clickable `[source, page]` citation chips and thumbs-up / thumbs-down feedback persisted to `POST /feedback`.

## Run Locally

1. **Start pgvector & FastAPI backend (Terminal 1, repo root):**
   ```powershell
   docker start day7-pgvector
   uv run uvicorn app.main:app --reload
   ```

2. **Start Next.js frontend (Terminal 2, `frontend/`):**
   ```powershell
   cd frontend
   npm run dev
   ```

3. Open `http://localhost:3000`.

## Screenshots

1. **Streaming Answer & Citation Chips:** `../docs/screenshots/day20-streaming-chat.png`
2. **Citation Page Preview & Thumbs Up/Down Feedback Saved:** `../docs/screenshots/day20-citations-feedback.png`
