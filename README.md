# Job Search Copilot

A personal job-search command center for data/AI job seekers: track
every application through a pipeline, score your resume against any
posting with a transparent breakdown, and walk into interviews with
questions and stories prepared for that exact role.

Built with Flask + SQLite. Dark, glassy, violet-accented UI with a
light mode, count-up stats, and charts that draw in.

## What it does

**Pipeline tracking**
- Applications with company, role, location, salary range, posting URL,
  source, dates, notes, and the full job description.
- Stages: Saved → Applied → Screening → Interview → Offer, plus
  Rejected / Withdrawn. A Kanban board moves cards between stages; a
  list view filters and searches.
- Every stage change, note, follow-up, and match score lands on a
  per-application activity timeline.
- Follow-up dates with overdue / due-soon highlighting on the
  dashboard, board, and list.

**Resume Match**
- Paste a resume (or reuse a saved one) and a job description.
- The score is real computation, not a magic number: the JD's skills
  are weighted by mention frequency (requirements sections count
  extra), your coverage of that weight is 70% of the score, and
  keyword coverage of the posting's top terms is the other 30%.
- Reports show matched and missing skills with JD mention counts, a
  keyword check, and concrete fixes ordered by impact. Reports save
  against an application.

**Interview prep**
- Likely questions generated from the posting's highest-weight skills
  (SQL gets a window-function question; A/B testing gets a
  ship-it-or-not question).
- A STAR story bank tagged by skill — the prep page surfaces the
  stories that fit the role.
- A per-application prep checklist with progress tracking.

**Dashboard**
- Pipeline funnel, applications-per-week chart, response rate,
  upcoming follow-ups, recent activity, best match so far.
- Ctrl-K search across applications, stories, and pages.

## Run it

```bash
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5006 — click **Explore the demo search** to see
a seeded pipeline of 14 applications, two real match reports, and a
STAR bank. Or sign up and start your own search. Demo data is
fictional; your account's data is isolated from everyone else's.

## Tests

```bash
python -m pytest tests/
```

15 tests: auth, per-user isolation, application CRUD, stage
transitions with timeline logging, follow-up overdue logic, the
matcher on a known fixture (exact matched/missing skills), story CRUD,
the search API, and deployment config (env DB path, health endpoint).

## Deployment

A Docker Compose package lives in `deploy/` (own container, memory
limit, SQLite on a named volume, generated session secret, health
check, and a smoke test that logs in as the demo user). The database
path comes from `JOB_COPILOT_DB` and the session secret from
`JOB_COPILOT_SECRET`, so the same image runs anywhere:

```bash
docker build -t job-search-copilot .
docker run -p 5006:5006 -e JOB_COPILOT_SECRET=change-me job-search-copilot
```

## Design notes

Dark-first design system: near-black violet-tinted background, soft
violet glow, glassy panels, thin borders, a fixed sidebar, pill
buttons, and large tabular numerals. Chart.js is served locally so
the app runs fully offline. The matcher lives in `matcher.py` — a
skill dictionary with aliases, TF-IDF-style JD weighting, and
template-driven question generation, all unit-tested.

## Roadmap

Live deployment, email import of application confirmations, calendar
integration for interview scheduling, weekly application goals.
