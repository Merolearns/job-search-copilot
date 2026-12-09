"""SQLite storage for the job search copilot.

One user's search is fully isolated from every other's: every row that
belongs to a search carries user_id, and applications own their
timeline, match reports, and prep checklist.
"""
import os
import sqlite3
from pathlib import Path

# JOB_COPILOT_DB points at a persistent volume in deployment; locally the
# database sits next to the code.
DB_PATH = Path(os.environ.get(
    "JOB_COPILOT_DB",
    Path(__file__).with_name("job_search_copilot.db")))

STAGES = ["saved", "applied", "screening", "interview", "offer",
          "rejected", "withdrawn"]
ACTIVE_STAGES = ["saved", "applied", "screening", "interview"]
CLOSED_STAGES = ["offer", "rejected", "withdrawn"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS resumes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    salary_min INTEGER,
    salary_max INTEGER,
    job_url TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'saved'
        CHECK (stage IN ('saved','applied','screening','interview',
                         'offer','rejected','withdrawn')),
    date_applied TEXT,
    next_follow_up TEXT,
    notes TEXT NOT NULL DEFAULT '',
    jd_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL REFERENCES applications(id),
    kind TEXT NOT NULL CHECK (kind IN ('created','stage','note','follow_up','match')),
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS match_reports (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    application_id INTEGER REFERENCES applications(id),
    resume_title TEXT NOT NULL DEFAULT '',
    score INTEGER NOT NULL,
    skill_score REAL NOT NULL,
    keyword_coverage REAL NOT NULL,
    matched_json TEXT NOT NULL DEFAULT '[]',
    missing_json TEXT NOT NULL DEFAULT '[]',
    keywords_json TEXT NOT NULL DEFAULT '[]',
    suggestions_json TEXT NOT NULL DEFAULT '[]',
    jd_excerpt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS stories (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    situation TEXT NOT NULL DEFAULT '',
    task TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    skills TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS prep_checklist (
    id INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL REFERENCES applications(id),
    label TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0
);
"""

DEFAULT_CHECKLIST = [
    "Research the company — product, team, recent news",
    "Re-read the job description and mark the top 5 skills",
    "Review your STAR stories for this role",
    "Prepare 3 questions to ask them",
    "Confirm time, link, and who you'll meet",
    "Send a thank-you note within 24 hours",
]


def get_db(path=None):
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path=None):
    conn = get_db(path)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
