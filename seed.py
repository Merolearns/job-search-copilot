"""Seed a realistic demo job search so the app demos beautifully.

Everything here is fictional demo data (invented companies). Seeding
only happens when the users table is empty. Match reports are computed
by the real matcher, so the demo numbers are honest.
"""
import json
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import db as dbmod
import matcher

DEMO_EMAIL = "demo@jobcopilot.app"
DEMO_PASSWORD = "demo-password"

DEMO_RESUME = """Amr Mahmoud — Data Analyst / ML Engineer

SUMMARY
Data analyst with 2 years turning raw operational data into decisions.
Python, SQL, and machine learning; built dashboards used daily by
operations teams and a churn model that flagged at-risk accounts
3 weeks earlier than the old report.

EXPERIENCE
Data Analyst Intern, Order and Go (2025)
- Built ETL pipelines in Python and SQL moving 1.2M order rows/day
  into PostgreSQL; cut manual reporting from 6 hours to 20 minutes.
- Shipped Tableau dashboards for fulfillment KPIs; ops team used them
  in daily standups.
- Ran A/B testing analysis on checkout flow; found a 4.1% conversion
  lift segment the team shipped.
- Wrote data quality checks that caught duplicate shipments before
  customers noticed.

PROJECTS
- Churn predictor: scikit-learn model (gradient boosting) on customer
  activity; 0.87 AUC, served behind a Flask API with a web UI.
- RAG document assistant: LLM + vector search over PDFs with cited
  answers; evaluated retrieval quality with a custom harness.
- Data observability tool: contract validation + profiling for CSV
  datasets, scheduled monitoring and alerts.

SKILLS
Python, SQL, Pandas, NumPy, scikit-learn, PostgreSQL, Tableau, Excel,
Git, Flask, REST APIs, statistics, data analysis, dashboards, ETL,
machine learning, NLP basics, LLMs, RAG, A/B testing, data quality.
"""

JD_HELIOS = """Data Analyst — Helios Health

About the role: You will own reporting for our care operations team,
building dashboards and analyses that drive staffing decisions.

Responsibilities:
- Build and maintain SQL models and Tableau dashboards for operations
- Partner with stakeholders across operations and product
- Run A/B testing analysis and present findings to leadership
- Own data quality checks on incoming feeds

Requirements:
- 2+ years of SQL and Python (Pandas) in an analytics role
- Strong statistics and A/B testing experience
- Tableau or Power BI dashboards used by real teams
- Experience with dbt and Snowflake is a plus
- Clear stakeholder communication; you will present to executives
"""

JD_LUMEN = """Machine Learning Engineer — Lumen AI

We are building LLM features for document understanding. You will own
retrieval quality and model evaluation for our RAG product.

Responsibilities:
- Improve RAG retrieval and answer quality with rigorous evaluation
- Ship LLM features behind APIs; monitor quality in production
- Build data pipelines for training and evaluation sets

Requirements:
- Strong Python; PyTorch or TensorFlow experience
- Hands-on LLM work: RAG, prompt engineering, model evaluation
- MLOps basics: Docker, CI/CD, model monitoring
- SQL and data pipeline experience (Airflow a plus)
- You care about evaluation harnesses, not just demos
"""

# (company, role, location, stage, days_ago_applied, follow_up_in_days,
#  salary_min, salary_max, source, jd)
APPLICATIONS = [
    ("Helios Health", "Data Analyst", "Remote (US)", "interview", 24, 2,
     95000, 120000, "LinkedIn", JD_HELIOS),
    ("Lumen AI", "Machine Learning Engineer", "San Francisco, CA", "screening", 12, 1,
     140000, 175000, "Referral", JD_LUMEN),
    ("Northwind Analytics", "Senior Data Analyst", "Austin, TX", "applied", 9, -2,
     110000, 135000, "Company site", ""),
    ("Cedar Financial", "Data Engineer", "Chicago, IL", "applied", 6, 3,
     125000, 150000, "LinkedIn", ""),
    ("BrightCart", "Analytics Engineer", "Remote (US)", "screening", 15, 0,
     115000, 140000, "Indeed", ""),
    ("Meadow Robotics", "ML Engineer, Perception", "Boston, MA", "applied", 4, 5,
     150000, 185000, "Company site", ""),
    ("Atlas Logistics", "Data Analyst", "Denver, CO", "interview", 31, 4,
     90000, 110000, "Referral", ""),
    ("Fernwood Bank", "BI Analyst", "Charlotte, NC", "offer", 45, None,
     98000, 118000, "LinkedIn", ""),
    ("Solstice Energy", "Data Scientist", "Remote (US)", "saved", None, None,
     130000, 160000, "Saved from search", ""),
    ("Harbor Insurance", "Data Analyst", "Seattle, WA", "saved", None, None,
     92000, 112000, "Saved from search", ""),
    ("Quantia", "Applied ML Engineer", "New York, NY", "applied", 2, 6,
     160000, 200000, "Company site", ""),
    ("Willow Health", "Analytics Manager", "Remote (US)", "rejected", 52, None,
     140000, 170000, "LinkedIn", ""),
    ("Pinnacle Retail", "Data Analyst", "Dallas, TX", "rejected", 38, None,
     88000, 105000, "Indeed", ""),
    ("Orchid Travel", "Growth Analyst", "Los Angeles, CA", "withdrawn", 29, None,
     100000, 125000, "LinkedIn", ""),
]

STORIES = [
    ("Caught the duplicate shipments",
     "Our fulfillment report showed a sudden spike in shipped orders that nobody could explain.",
     "Find whether it was real growth or a data problem before leadership acted on it.",
     "I traced the pipeline end to end, found a join fan-out double-counting orders, added a data quality check that flags duplicates at ingest, and backfilled the affected week.",
     "Caught 1,400 duplicate shipments before customers were charged twice; the check still runs daily.",
     "SQL, data quality, ETL, stakeholder communication"),
    ("The dashboard that replaced a spreadsheet",
     "Ops leads were spending Monday mornings assembling numbers from four spreadsheets.",
     "Give them one trusted view of fulfillment KPIs they would actually open daily.",
     "I interviewed the leads, built Tableau dashboards on modeled SQL tables, and iterated weekly on their feedback for a month.",
     "Reporting time fell from 6 hours to 20 minutes; the dashboard became the standup source of truth.",
     "Tableau, dashboards, SQL, stakeholder communication"),
    ("Churn model that bought three weeks",
     "Account managers learned about churn only after customers cancelled.",
     "Flag at-risk accounts early enough to intervene.",
     "I built a scikit-learn gradient boosting model on activity features, validated with time-based splits, and shipped a simple risk list the team reviewed weekly.",
     "Flagged at-risk accounts 3 weeks earlier than the old report; 0.87 AUC on held-out data.",
     "machine learning, scikit-learn, Python, model evaluation"),
]

STAGE_PATH = ["saved", "applied", "screening", "interview", "offer"]


def _d(days_ago):
    return (date.today() - timedelta(days=days_ago)).isoformat()


def seed_demo(conn):
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return False

    pw = generate_password_hash(DEMO_PASSWORD, method="pbkdf2:sha256")
    cur = conn.execute(
        "INSERT INTO users (email, name, password_hash) VALUES (?, ?, ?)",
        (DEMO_EMAIL, "Amr Mahmoud", pw))
    uid = cur.lastrowid

    conn.execute(
        "INSERT INTO resumes (user_id, title, body, is_default) VALUES (?, ?, ?, 1)",
        (uid, "Data Analyst — master resume", DEMO_RESUME))

    app_ids = {}
    for (company, role, loc, stage, applied_ago, fu_in, smin, smax,
         source, jd) in APPLICATIONS:
        created_ago = (applied_ago + 3) if applied_ago is not None else 5
        date_applied = _d(applied_ago) if applied_ago is not None else None
        follow_up = ((date.today() + timedelta(days=fu_in)).isoformat()
                     if fu_in is not None else None)
        cur = conn.execute(
            """INSERT INTO applications
               (user_id, company, role, location, salary_min, salary_max,
                source, stage, date_applied, next_follow_up, jd_text,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                       datetime('now', ?), datetime('now', ?))""",
            (uid, company, role, loc, smin, smax, source, stage,
             date_applied, follow_up, jd,
             f"-{created_ago} days", f"-{max(created_ago - 2, 0)} days"))
        aid = cur.lastrowid
        app_ids[company] = aid

        conn.execute(
            "INSERT INTO activity (application_id, kind, detail, created_at) "
            "VALUES (?, 'created', ?, datetime('now', ?))",
            (aid, f"Added from {source}", f"-{created_ago} days"))
        # Walk the stage path so the timeline tells the real story.
        if stage in STAGE_PATH:
            path = STAGE_PATH[1:STAGE_PATH.index(stage) + 1]
        elif stage in ("rejected", "withdrawn"):
            path = ["applied", stage]
        else:
            path = []
        for i, st in enumerate(path):
            ago = max(created_ago - 2 - i * 4, 0)
            prev = path[i - 1] if i else "saved"
            conn.execute(
                "INSERT INTO activity (application_id, kind, detail, created_at) "
                "VALUES (?, 'stage', ?, datetime('now', ?))",
                (aid, f"{prev.capitalize()} → {st.capitalize()}", f"-{ago} days"))
        for sort, label in enumerate(dbmod.DEFAULT_CHECKLIST):
            conn.execute(
                "INSERT INTO prep_checklist (application_id, label, done, sort) "
                "VALUES (?, ?, ?, ?)",
                (aid, label, 1 if (stage in ("interview", "offer") and sort < 3) else 0, sort))

    # Two honest match reports, computed by the matcher.
    for company, jd in (("Helios Health", JD_HELIOS), ("Lumen AI", JD_LUMEN)):
        rep = matcher.match(DEMO_RESUME, jd)
        cur = conn.execute(
            """INSERT INTO match_reports
               (user_id, application_id, resume_title, score, skill_score,
                keyword_coverage, matched_json, missing_json, keywords_json,
                suggestions_json, jd_excerpt, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '-3 days'))""",
            (uid, app_ids[company], "Data Analyst — master resume",
             rep["score"], rep["skill_score"], rep["keyword_coverage"],
             json.dumps(rep["matched"]), json.dumps(rep["missing"]),
             json.dumps(rep["keywords"]), json.dumps(rep["suggestions"]),
             jd.strip()[:280]))
        conn.execute(
            "INSERT INTO activity (application_id, kind, detail, created_at) "
            "VALUES (?, 'match', ?, datetime('now', '-3 days'))",
            (app_ids[company], f"Resume match scored {rep['score']}/100"))

    for title, sit, task, action, result, skills in STORIES:
        conn.execute(
            """INSERT INTO stories (user_id, title, situation, task, action, result, skills)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uid, title, sit, task, action, result, skills))

    conn.commit()
    return True


if __name__ == "__main__":
    conn = dbmod.get_db()
    dbmod.init_db()
    print("seeded" if seed_demo(conn) else "already has users — skipped")
