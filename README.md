# VTrace-Local  (Python only - no Node/npm needed)

Paste any public GitHub repo link; VTrace clones it, indexes code + commit history, then explains
the repo, answers questions with file evidence, and explains WHY each commit was made.

## Setup (once)  - in the VS Code terminal, inside this folder
    python3 -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
    pip install -r requirements.txt

## Turn on the AI (recommended)  - edit .env
    LLM_PROVIDER=gemini      # free tier: key from https://aistudio.google.com/apikey
    LLM_API_KEY=your-key
(other options: groq, anthropic, openai, or ollama = free + offline, no key). Without AI,
everything still works but shows evidence instead of written explanations.

## Run
    uvicorn backend.app.main:app --port 8001 --reload
Open http://127.0.0.1:8001

## Tests
    python -m pytest backend/tests

Note: the old React app in ./frontend is optional and no longer needed.
