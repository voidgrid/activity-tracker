# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

A testable local interface is working: day/week/month calendar views with an HTMX checkbox interface, roll-ups, a comparison view, and an insights view, backed by Flask + SQLAlchemy + Alembic on SQLite. The app is containerized (Dockerfile + docker-compose.yml); actual deployment (Traefik middleware, Forgejo registry, the running host) is handled from a separate Claude project, not this one.

## Commands

- `uv sync` — install dependencies
- `uv run alembic upgrade head` — create/update `instance/activity_tracker.db` (runs schema + seed migrations)
- `uv run alembic downgrade -1` — roll back one migration
- `uv run pytest` — run the test suite (uses a temp-file SQLite DB per test, no need to run migrations first)
- `uv run flask --app src/activity_tracker/app run` — run the dev server, then visit `localhost:5000/` (redirects to today's entry view)
- `uv run gunicorn activity_tracker.wsgi:app` — run via Gunicorn (matches production entrypoint)
- `docker compose up --build` — build and run the containerized app locally at `localhost:8000` (runs migrations automatically on start, persists `instance/` in a named volume)
- `uv run python scripts/seed_fake_data.py` — dev-only helper that populates ~30 days of fake entries (including a few deliberate status day-after pattern matches/breaks) against whatever `instance/activity_tracker.db` currently points to, for manually exercising views that need real data

## What this project is

A self-hosted activity tracker: users check off daily activities across categories, each activity has a point score, and the scores are visualized on a calendar (day/week/month views) using bars per day. The explicit non-goal is correlating activity with how the user physically feels — that comparison is left to the user's own judgment, not tracked as data.

## Architecture

- **Deployment**: Docker-first. `Dockerfile` is a two-layer `uv sync` build (deps installed before app code is copied in, so dependency changes don't invalidate the code layer) on `python:3.12-slim`, running as `gunicorn activity_tracker.wsgi:app` on port 8000. `docker-entrypoint.sh` runs `alembic upgrade head` before exec-ing the container's `CMD`, so the schema is always current on container start — don't bypass this by changing the entrypoint without preserving that migration step. `docker-compose.yml` is for local build/run only (named volume for `/app/instance`); it is not what the separate deployment project uses to actually run this in production.
- **Backend**: Python/Flask, served via Gunicorn in production (`src/activity_tracker/wsgi.py`; README says "Gnuicorn" — this is a typo for Gunicorn).
- **Database**: SQLite, via SQLAlchemy models (`src/activity_tracker/models.py`) and Alembic migrations (`migrations/`). Chosen for its fit with the workload — an embedded DB taking frequent small writes from a Python/Gunicorn app, with WAL-mode concurrency and no extra infra needed in Docker. Revisit and switch to DuckDB if the app later needs heavy analytical/aggregation queries (e.g. large historical rollups or ad hoc analysis across years of data) that outgrow SQLite's OLTP-oriented design.
- **Data model**: single-user — `categories` (`is_status` marks a status category, see below), `activities` (belongs to a category, has a `score`, `is_active` for retiring without deleting history, `status_color` only used by status-category activities), `entries` (one row per activity/day checkoff, unique on `(activity_id, entry_date)`).
- **Auth**: none in-app. This is a single-user app; access is restricted externally via Traefik middleware in front of the container once deployed. Do not add login/session/user code to the app itself.
- **Frontend**: Reactive/responsive web UI, must work well on phone, tablet, laptop, and desktop. Server-rendered HTML with HTMX for partial-page interactivity — no separate JSON/REST API, since this is a single-user personal-use app with no external consumers. HTMX is vendored locally in `static/`, not loaded from a CDN.
- **Container registry**: Forgejo will host the Docker image once containerization work begins (not yet set up).
- **Config**: Activities and their categories/scores should be admin-configurable, not hardcoded — see the seed categories below as the initial data, not a fixed schema.
- **Calendar views**: Day, week, and month views are all grids of day cells (each showing that day's activity bars), with a separate roll-up summary shown underneath the view rather than inside each cell. Week view is always 7 days; `Config.WEEK_START` (0=Monday..6=Sunday, env var `WEEK_START`) controls where weeks/month grids start — currently a hardcoded setting, not yet user-editable in the UI. Month view shows one cell per day in that month, with leading blank cells to align to the week-start day.
- **Entry view vs. day view**: two distinct single-day screens. `/entry/<date>` is the checkbox interface for logging activities (`_day_activities.html` partial, swapped in via HTMX on `/entry/<date>/activities/<id>/toggle`). `/day/<date>` is a read-only single-day calendar view (bars per category, like a zoomed-in week/month cell) — no checkboxes. Each links to the other. `/` redirects to today's entry view.
- **Routes** (`src/activity_tracker/app.py`): `/entry/<date>`, `/day/<date>` (also renders the entry checklist below the calendar bars), `/week/<date>`, `/month/<year>/<month>`, `/compare/<period>`, `/insights`. Roll-up/bar math lives in `src/activity_tracker/rollups.py` (`get_day_summary`, `get_range_summaries`, `total_score`, `aggregate_categories`), shared by all views.
- **Insights**: `/insights` shows a fixed, hardcoded day-after pattern (`find_day_after_pattern` in `rollups.py`, activity names configured via `INSIGHT_FIRST_ACTIVITY`/`INSIGHT_SECOND_ACTIVITY` in `app.py`) — deliberately not a general-purpose pattern picker, per the initial "keep it simple" ask. Also lists the days that broke the pattern in each direction (checked with no follow-up, or checked with nothing the day before).
- **Category colors**: `CATEGORY_COLORS` in `app.py` assigns each category a distinct bar color (cycled by `Category.sort_order` index), injected into templates via a context processor as `category_colors`. Deliberately avoids yellow/red/green (warning-color associations) — currently blue/purple/teal/pink.
- **View data pattern**: `day_view`/`week_view`/`month_view` each build their render context via a `build_*_block(session, ...)` helper (`build_day_block`, `build_week_block`, `build_month_block` in `app.py`) that returns a single dict passed to the template as `data`. The templates (`_day_block.html`, `_week_block.html`, `_month_block.html`) read from `data.*` rather than top-level context vars, so the exact same partials render both the single-period views and each stacked block on the comparison page — don't reintroduce top-level context vars for these, keep everything under `data`.
- **Comparison view**: `/compare/<period>` (`period` = `day`/`week`/`month`) reads repeatable `?at=` query params (ISO dates for day/week; `YYYY-MM` for month) and stacks one block per selected period below a visual picker. Comparisons are same-granularity only — no mixing day/week/month. `compare.html` includes the right block partial dynamically via `block_partial`, and the right picker partial via `picker_partial` (both template-name strings picked in the route, same dynamic-include pattern).
- **Comparison picker**: no JS — selecting a period is a plain link back to `/compare/<period>` that adds/removes that period from `at` (`toggle_at()` in `app.py`), exactly like every other nav link in the app. A separate `?view=` param (`YYYY-MM` for day/week, `YYYY` for month) pages the picker to a different month/year independently of what's selected in `at`, so picks made on one month survive paging to another (`build_day_week_picker`/`build_month_picker` in `app.py`, `_compare_picker_days.html`/`_compare_picker_months.html`). For the week picker, `at` values are normalized to each week's Monday-anchor immediately on parse (see the comment in `compare_view`) so the picker's per-row "selected" highlighting and the block list always agree on what a given `at` value means — don't remove that normalization or a non-anchor date in `at` will silently fail to highlight.
- **Status categories**: a category with `is_status=True` (currently just "Status") is a different kind of thing from a scored category — its activities always have `score=0` and are excluded from every bar/roll-up/total by `rollups._ordered_categories()` (the single choke point `DaySummary.categories` is built from). Instead, checking a status activity tints that day's background: `Activity.status_color` (hex) is combined via `status_background()` in `app.py` into a solid color (one checked) or a `linear-gradient` (multiple checked, in category/activity sort order — `rollups.get_day_status_colors`/`get_range_status_colors`). Applied as inline `style="background: ...; color: #1a1a1a;"` on `.day-status-panel` (single-day view, `_day_block.html`) and directly on `.day-cell` (week/month grids, `_day_cell.html`) — never as a persistent CSS rule, since the tint must not apply when nothing's checked. The entry view still lists status activities as normal checkboxes (it queries `Category` directly, not through `_ordered_categories()`) but hides the `(score)` suffix for them (`_day_activities.html`, `{% if not category.is_status %}`). New status activities need a `status_color` set at seed/creation time or they won't tint anything (colors with no falsy check silently produce no background). The two seeded colors (`#80ffd9`, `#ba6ffc`) are user-chosen — status backgrounds are a different visual language from category bars, so the "avoid yellow/red/green" rule for `CATEGORY_COLORS` doesn't apply here.
- **Status tint visibility**: the inner boxes that normally show a grey `--bar-bg` background (`.single-day-bars` in `_day_block.html`, `.bars` in `_day_cell.html`) must be forced `background: transparent` inline whenever a status tint is active on their parent — otherwise the grey box paints over almost the entire panel and only a thin sliver of the tint shows at the edges. Don't drop that `background: transparent` override when touching these templates.
- **Roll-up bars are horizontal**, deliberately different from the vertical bars used everywhere else (day cells, single-day view). `_rollup_bars.html` (`.rollup-bars-horizontal`/`.hbar-row`/`.hbar-track`/`.hbar-fill`) is only used for the week/month "Total: N" roll-up — don't reuse `.single-day-bars`/`.bar-column` there or vice versa.

## Open design questions (from README TODO)

- [x] Choose DB (SQLite)
- [x] Define final categories (see below)
- [x] Define final activities (see below)
- [dropped] OIDC integration — single-user app, access restricted externally via Traefik middleware instead
- [x] Compare days, weeks, and months against each other based on their roll-ups (see `/compare/<period>` above)
- Design interface
- Traefik middleware access control (deployment-time, not in-app)

## Categories and activities (defined in README, admin-configurable at runtime)

- **Home**: Morning Routine (1), Made Myself Food (1), Washed the Dishes (1), Other Housework (1), Other Activities (1)
- **Exercise**: Mila Workout (1), Went to the Gym (2), Walked the Dog (2)
- **Out of the House**: Short Trip — Church or Appointment (1), Medium Trip — Mall or Errands (2), Long Trip — All Day (3)
- **Status** (status category, no scores — see Status categories above): Wanted to go back to bed (`#80ffd9`), Did too much (`#ba6ffc`)
