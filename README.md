# stem-lab

STEM Reasoning Lab: an AI tutor for Vietnamese students (grades 6–12) in maths, physics and chemistry.
Students pick a challenge or type their own problem, write their working and final answer, and get a
structured explanation, progressive hints, misconception feedback and a check of their answer.

| Folder | What it is |
| --- | --- |
| [`stem-lab-fe/`](stem-lab-fe) | Web app: Next.js 16, React 19, TypeScript |
| [`stem-lab-be/`](stem-lab-be) | API: FastAPI, SQLAlchemy 2, Alembic, OpenAI Responses API |

## How it works

- **Accounts:** email + password. The API returns a 15-minute access token and keeps a rotating
  refresh token in an `httpOnly` cookie (`stemlab_refresh`, path `/api/auth`). The web app renews the
  access token automatically.
- **Analysis modes:** *direct* (one short solution), *guided* (one solution with checkpoints) and
  *self-consistency* (3–9 independent samples run in parallel; the answer most samples agree on wins,
  preferring answers that pass the answer key).
- **Checking:** curated problems have an answer key (numeric or balanced chemical equation). Both the
  AI's answer and the student's *final answer* are checked against it. Custom problems have no key, so
  they are only compared across samples.
- **Progress:** mastery per skill counts the student's own checked answers, only the first graded
  attempt per problem; streaks and the daily limit use `APP_TIMEZONE` (default `Asia/Ho_Chi_Minh`).
- **Limits:** each student has a daily budget of model calls (an analysis costs one call per sample) and
  one analysis running at a time; each API process runs at most `MAX_CONCURRENT_ANALYSES` analyses;
  login and sign-up are rate-limited per IP; custom problems that are not maths, physics or chemistry
  are refused.

## Run everything with Docker

```bash
cp .env.example .env    # set POSTGRES_PASSWORD, SECRET_KEY and OPENAI_API_KEY
docker compose up --build
```

- Web app: http://localhost:3001
- API: http://localhost:8001/api (OpenAPI docs at http://localhost:8001/docs)

The API container runs `alembic upgrade head` and `python -m app.scripts.sync_problems` on start. `NEXT_PUBLIC_API_BASE_URL` is baked into the
web bundle at build time, so rebuild the `web` image after changing it.

If the PostgreSQL volume was created with an older password, sync it with:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /scripts/sync-postgres-password.sql'
```

## Local development

API (Python 3.12+):

```bash
cd stem-lab-be
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # SQLite by default; add OPENAI_API_KEY
alembic upgrade head
uvicorn app.main:app --reload --port 8001
```

Web app (Node.js 20.9+; CI uses 22):

```bash
cd stem-lab-fe
npm ci
cp .env.example .env.local    # NEXT_PUBLIC_API_BASE_URL=http://localhost:8001/api
npm run dev                   # http://localhost:3001
```

## Checks

```bash
# stem-lab-be
ruff check . && ruff format --check . && mypy app tests && pytest -q
alembic upgrade head && alembic check

# stem-lab-fe
npm run lint && npm run typecheck && npm run build
```

GitHub Actions runs all of these, the migrations on PostgreSQL 16 and SQLite, and both Docker builds
(`.github/workflows/ci.yml`).

## Configuration

API settings are environment variables (see `stem-lab-be/.env.example`). The important ones:

| Variable | Default | Notes |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Outside `development`/`test` the API refuses to start with the sample `SECRET_KEY`. |
| `SECRET_KEY` | dev-only value | At least 32 characters. Signs access tokens. |
| `DATABASE_URL` | `sqlite:///./stemlab.db` | PostgreSQL: `postgresql+psycopg://user:pass@host:5432/db`. |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | – , `gpt-6-luna` | Without a key `/api/health` reports `model_ready: false` and analyses return 503. |
| `OPENAI_MAX_OUTPUT_TOKENS` | `1400` | Raise it if analyses fail with "trả lời chưa hết". |
| `SELF_CONSISTENCY_SAMPLES` | `5` | Default sample count (3–9). |
| `REASON_DAILY_LIMIT` | `100` | Model calls per student per local day (guided = 1, self-consistency = one per sample); `0` turns it off. Failed analyses are not counted. |
| `GLOBAL_DAILY_CALL_LIMIT` | `0` (off) | Model calls across all students per local day; protects the OpenAI bill. |
| `MAX_CONCURRENT_ANALYSES` | `8` | Analyses one API process runs at once; more get 503 instead of queueing. |
| `LOGIN_RATE_LIMIT` / `REGISTER_RATE_LIMIT` | `10` per 5 min / `5` per hour | Per client IP (and per email for login). In memory per API process; behind a proxy set `FORWARDED_ALLOW_IPS` so uvicorn sees the real client IP. |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `10`, `10` | PostgreSQL connection pool per API process. |
| `APP_TIMEZONE` | `Asia/Ho_Chi_Minh` | Day boundary for streaks and the daily limit. |
| `BACKEND_CORS_ORIGINS` | `http://localhost:3001,…` | Comma-separated web origins. |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | `false`, `lax` | Behind HTTPS use `COOKIE_SECURE=true` (the API logs a warning when it is off outside development). If web and API are on different sites (not just subdomains), use `COOKIE_SAMESITE=none`, which needs `COOKIE_SECURE=true`. |

## Database migrations

If the database password contains `@ : / # %`, URL-encode it in `DATABASE_URL` (`p@ss` -> `p%40ss`).

Migrations live in `stem-lab-be/alembic/versions`. Each revision lists its own operations, so model
changes need a new revision (`alembic revision --autogenerate -m "…"`), checked with `alembic check`.
The first migration seeds a frozen copy of the problem bank. `app/services/problem_bank.py` is the
source of truth afterwards: `python -m app.scripts.sync_problems` adds new problems, updates changed ones
and deactivates removed ones (the Docker image runs it on every start).
