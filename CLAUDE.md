# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

Backend + DB skeleton is in place: a Flask app factory, SQLAlchemy models, and Alembic migrations (schema + seed data). No routes/templates/HTMX, Docker, or OIDC yet.

## Commands

- `uv sync` — install dependencies
- `uv run alembic upgrade head` — create/update `instance/activity_tracker.db` (runs schema + seed migrations)
- `uv run alembic downgrade -1` — roll back one migration
- `uv run pytest` — run the test suite (models use an in-memory SQLite DB, no need to run migrations first)
- `uv run flask --app src/activity_tracker/app run` — run the dev server, then `curl localhost:5000/healthz`
- `uv run gunicorn activity_tracker.wsgi:app` — run via Gunicorn (matches production entrypoint)

## What this project is

A self-hosted activity tracker: users check off daily activities across categories, each activity has a point score, and the scores are visualized on a calendar (day/week/month views) using bars per day. The explicit non-goal is correlating activity with how the user physically feels — that comparison is left to the user's own judgment, not tracked as data.

## Architecture

- **Deployment**: Docker-first (not yet containerized).
- **Backend**: Python/Flask, served via Gunicorn in production (`src/activity_tracker/wsgi.py`; README says "Gnuicorn" — this is a typo for Gunicorn).
- **Database**: SQLite, via SQLAlchemy models (`src/activity_tracker/models.py`) and Alembic migrations (`migrations/`). Chosen for its fit with the workload — an embedded DB taking frequent small writes from a Python/Gunicorn app, with WAL-mode concurrency and no extra infra needed in Docker. Revisit and switch to DuckDB if the app later needs heavy analytical/aggregation queries (e.g. large historical rollups or ad hoc analysis across years of data) that outgrow SQLite's OLTP-oriented design.
- **Data model**: `users` (one row per person — the app is for two people; `oidc_subject` is nullable until OIDC lands), `categories`, `activities` (belongs to a category, has a `score`, `is_active` for retiring without deleting history), `entries` (one row per user/activity/day checkoff, unique on `(user_id, activity_id, entry_date)`).
- **Auth**: OIDC (OpenID Connect), sourced from the state (state-provided identity provider). Security is a stated priority: nothing should be exposed that would let a bad actor access the site.
- **Frontend**: Reactive/responsive web UI, must work well on phone, tablet, laptop, and desktop. Server-rendered HTML with HTMX for partial-page interactivity — no separate JSON/REST API, since this is a single personal-use app (for the user and their wife) with no external consumers.
- **Container registry**: Forgejo will host the Docker image once containerization work begins (not yet set up).
- **Config**: Activities and their categories/scores should be admin-configurable, not hardcoded — see the seed categories below as the initial data, not a fixed schema.
- **Calendar views**: Day, week, and month views are all grids of day cells (each showing that day's activity bars), with a separate roll-up summary shown underneath the view rather than inside each cell. Week view is always 7 days, with a configurable option for the week to start on Sunday or Monday. Month view shows one cell per day in that month.

## Open design questions (from README TODO)

- [x] Choose DB (SQLite)
- [x] Define final categories (see below)
- [x] Define final activities (see below)
- Design interface
- OIDC integration approach
- Compare days, weeks, and months against each other based on their roll-ups

## Categories and activities (defined in README, admin-configurable at runtime)

- **Home**: Morning Routine (1), Made Myself Food (1), Washed the Dishes (1), Other Housework (1), Other Activities (1)
- **Exercise**: Mila Workout (1), Went to the Gym (2), Walked the Dog (2)
- **Out of the House**: Short Trip — Church or Appointment (1), Medium Trip — Mall or Errands (2), Long Trip — All Day (3)
