# Activity Tracker Design Document
## Overview 

The goal is to design a basic activity tracker that tracks three categories of activity and displays them via a calendar view using bars on the calendar days to represent each type of activity. The main interface will be a screen to check off types of activity. Each activity will have a score assigned. The web interface should be reactive so it works well on phones, tablets, laptops, and desktops. It should have a database backend, duckdb or sqlite (open question), and have a config section where acitivites can be added and scores changed. The end goal is to have a calendar view with day, week, and month options so that the user can view their activity levels and compare to (not a tracked metric and won't be) how they physically feel after certain levels of activity.

## Design Specs

This should be a docker first application written in Python using Gnuicorn to serve the web site. This is a single-user app with no login/auth code inside the application itself — access is restricted externally via Traefik middleware in front of the container. Security is important and nothing should be exposed that would allow a bad actor to use the site.

### Containerization

`Dockerfile` builds the app on `python:3.12-slim` via `uv`, running `gunicorn` on port 8000; `docker-entrypoint.sh` runs migrations (`alembic upgrade head`) automatically before the server starts. `docker-compose.yml` is for building/running the container locally (a named volume persists the SQLite instance directory across restarts). No CI/registry pipeline — dev happens in this repo, and the deploy host (a separate Claude project) pulls this repo directly and builds/runs the image itself, the same pattern used for this user's other self-hosted apps. Rebuilds stay cheap because the Dockerfile installs dependencies in a layer before the app code is copied in, so Docker's build cache skips reinstalling deps on a code-only change.

### Database

SQLite is the chosen database. It fits the workload well: an embedded database taking frequent small writes (checkbox events) from a Python/Gunicorn web app, with mature concurrency support via WAL mode and no extra infrastructure to run in Docker. Revisit this choice and switch to DuckDB if the app grows heavy analytical/aggregation query needs (e.g. large historical rollups, ad hoc analysis across years of data) that outgrow SQLite's OLTP-oriented design — DuckDB's columnar/OLAP engine would be the better fit at that point.

### Web Stack

Server-rendered HTML (no separate JSON/REST API — this is a single personal-use app with no external consumers) using HTMX for partial-page interactivity (e.g. checking off activities, switching calendar views) without full page reloads.

Installable as a PWA on Android (manifest + icons + a minimal service worker just for install eligibility, no offline support for the dynamic pages) — no separate app-store build.

### Calendar Views

Every calendar view (day, week, month) is a set of day cells, each showing that day's activity bars (vertical), with a roll-up summary shown separately (e.g. underneath the view) rather than baked into each cell — the week/month roll-up is drawn as thin horizontal bars, deliberately different-looking from the vertical bars used everywhere else. Each category gets its own distinct bar color, chosen to stay away from yellow, red, and green so they don't read as warning colors.

- **Day view**: a single day, shown the same way a day cell would be (bars per category + roll-up) — the calendar-style zoomed-in view of one day. Distinct from the entry view below.
- **Week view**: seven days. Add an option to choose whether the week starts on Sunday or Monday.
- **Month view**: however many days are in the month, shown as individual day cells, with a roll-up at the bottom of the view.

### Status Categories

A different kind of category from the scored ones above: its activities have no score and never appear in any bar or roll-up. Instead, checking one tints that day's background (day cells and the single-day view) — checking more than one on the same day blends them into a gradient. Seeded: "Wanted to go back to bed" (`#80ffd9`) and "Did too much" (`#ba6ffc`) — yellow/red/green would still be fine here despite the "avoid yellow/red/green" rule for category bars above, since a background tint is a different visual language and doesn't read as a warning.

### Entry View

Separate from the calendar day view: the screen used to actually check off activities for a given day (the checkboxes described in the Overview). Links back and forth with the day view for that date.

### Comparison

Select multiple periods of the same type (days, weeks, or months — no mixing granularities) and see them stacked vertically for a quick visual comparison. Days show the existing single-day calendar bars (no roll-up math, just the visuals); weeks and months show their existing grid + roll-up bar chart, one per selected period.

### Insights

A simple, fixed pattern check (not a general-purpose analysis tool): how often "Did too much" is followed by "Wanted to go back to bed" the next day, plus the days that broke the pattern in either direction.

## TODO

[x] Choose DB (SQLite)
[x] Define categories (see Categories and Activities section)
[x] Define activities (see Categories and Activities section)
[ ] Design interface
[x] Compare days, weeks, and months against each other based on their roll-ups
[dropped] OIDC Integration — this is a single-user app; access is instead restricted externally via Traefik middleware (see below)
[x] Docker containerization (Dockerfile, docker-compose.yml for local build/run — see Containerization above)
[ ] Traefik middleware access control (added at deployment time, not in-app)

## Categories and Activities

### Home
- Morning Routine: Score 1
- Made Myself Food: Score 1
- Washed the Dishes: Score 1
- Other Housework: Score 1
- Other Activities: Score 1 

### Exercise
- Mila Workout: Score 1
- Went to the Gym: Score 2
- Walked the Dog: Score 2

### Out of the House
- Short Trip (Church or Appointment): Score 1
- Medium Trip (Mall or Errands): Score 2
- Long Trip (All Day): Score 3

### Status (status category — see Status Categories above, no scores)
- Wanted to go back to bed: `#80ffd9`
- Did too much: `#ba6ffc`
