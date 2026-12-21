# stem-lab-be

FastAPI backend for STEM Reasoning Lab: accounts, the curated problem bank, the OpenAI-powered
reasoning pipeline and learning progress.

- `app/api`: routes (`/api/health`, `/api/auth/*`, `/api/problems`, `/api/reason`, `/api/me/*`)
- `app/services/reasoning.py`: prompt building, parallel self-consistency sampling, answer selection
- `app/services/verifier.py`: answer-key checks (numeric, chemical equations)
- `app/services/learning.py`: streaks, mastery, dashboard, daily usage
- `alembic/`: database migrations

The model returns structured pedagogical output (concepts, short checkable steps, hints, answer)
instead of raw chain-of-thought. Problem statements and student answers are passed as data, and
upstream error details are logged rather than shown to users.

```bash
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8001
ruff check . && ruff format --check . && mypy app tests && pytest -q
```

Tests use a temporary SQLite database and a fake OpenAI engine, so they need no network or API key.
See the [project README](../README.md) for Docker and all settings.
