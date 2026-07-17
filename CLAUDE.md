# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This repository currently contains only a design document (`README.md`). No code, build tooling, tests, or dependency manifests exist yet. There are no build/lint/test commands to run until implementation begins — do not invent them.

## What this project is

A self-hosted activity tracker: users check off daily activities across categories, each activity has a point score, and the scores are visualized on a calendar (day/week/month views) using bars per day. The explicit non-goal is correlating activity with how the user physically feels — that comparison is left to the user's own judgment, not tracked as data.

## Intended architecture (per design doc, not yet built)

- **Deployment**: Docker-first.
- **Backend**: Python, served via Gunicorn (README says "Gnuicorn" — this is a typo for Gunicorn).
- **Database**: Not yet decided — choice between DuckDB and SQLite is an open TODO.
- **Auth**: OIDC (OpenID Connect), sourced from the state (state-provided identity provider). Security is a stated priority: nothing should be exposed that would let a bad actor access the site.
- **Frontend**: Reactive/responsive web UI, must work well on phone, tablet, laptop, and desktop.
- **Config**: Activities and their categories/scores should be admin-configurable, not hardcoded — see the seed categories below as the initial data, not a fixed schema.

## Open design questions (from README TODO)

- Choose DB (DuckDB vs SQLite)
- Define final categories
- Define final activities
- Design interface
- OIDC integration approach

## Initial categories and activities (seed data / example, expected to become configurable)

- **Home**: Morning Routine (1), Made Myself Food (1), Washed the Dishes (1), Other Housework (1), Other Activities (1)
- **Exercise**: Mila Workout (1), Went to the Gym (2), Walked the Dog (2)
- **Out of the House**: Short Trip — Church or Appointment (1), Medium Trip — Mall or Errands (2), Long Trip — All Day (3)
