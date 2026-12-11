"""Job Search Copilot test suite.

Covers auth, per-user isolation, application CRUD + stage transitions
with timeline logging, follow-up overdue logic, the resume matcher on
a known fixture, and STAR story CRUD.
"""
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

import matcher
from app import create_app


@pytest.fixture()
def app(tmp_path):
    return create_app(db_path=str(tmp_path / "test.db"), testing=True)


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf(client):
    html = client.get("/login").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def signup(client, email="a@test.dev", name="User A", password="password123"):
    return client.post("/signup", data={
        "csrf_token": csrf(client), "name": name,
        "email": email, "password": password})


def make_application(client, company="Helios Health", role="Data Analyst",
                     stage="applied", **extra):
    data = {"csrf_token": csrf(client), "company": company, "role": role,
            "stage": stage}
    data.update(extra)
    resp = client.post("/applications/new", data=data)
    m = re.search(r"/applications/(\d+)", resp.headers.get("Location", ""))
    return int(m.group(1)) if m else None


# -- auth -----------------------------------------------------------------

def test_signup_login_logout(client):
    signup(client)
    assert client.get("/dashboard").status_code == 200
    client.post("/logout", data={"csrf_token": csrf(client)})
    assert client.get("/dashboard").status_code == 302
    bad = client.post("/login", data={
        "csrf_token": csrf(client), "email": "a@test.dev",
        "password": "wrong-password"})
    assert b"Email or password" in bad.data
    good = client.post("/login", data={
        "csrf_token": csrf(client), "email": "a@test.dev",
        "password": "password123"})
    assert good.status_code == 302
    assert client.get("/dashboard").status_code == 200


def test_signup_rejects_short_password_and_duplicate(client):
    r = signup(client, password="short")
    assert b"8+ characters" in r.data
    signup(client)
    client.post("/logout", data={"csrf_token": csrf(client)})
    r = signup(client)
    assert b"already has an account" in r.data


def test_csrf_required(client):
    r = client.post("/signup", data={"name": "X", "email": "x@test.dev",
                                     "password": "password123"})
    assert r.status_code == 400


# -- applications -----------------------------------------------------------

def test_application_crud_and_stage_timeline(client, app):
    signup(client)
    aid = make_application(client)
    assert aid
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Helios Health" in detail

    client.post(f"/applications/{aid}/stage", data={
        "csrf_token": csrf(client), "stage": "screening"})
    client.post(f"/applications/{aid}/stage", data={
        "csrf_token": csrf(client), "stage": "interview"})
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Applied → Screening" in detail
    assert "Screening → Interview" in detail

    client.post(f"/applications/{aid}/note", data={
        "csrf_token": csrf(client), "note": "Recruiter called Tuesday"})
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Recruiter called Tuesday" in detail

    client.post(f"/applications/{aid}/delete",
                data={"csrf_token": csrf(client)})
    assert client.get(f"/applications/{aid}").status_code == 404


def test_stage_move_sets_date_applied(client):
    signup(client)
    aid = make_application(client, stage="saved")
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Not yet" in detail
    client.post(f"/applications/{aid}/stage", data={
        "csrf_token": csrf(client), "stage": "applied"})
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert date.today().isoformat() in detail


def test_follow_up_overdue_logic(client):
    signup(client)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    aid = make_application(client, next_follow_up=yesterday)
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Follow-up overdue" in detail
    dash = client.get("/dashboard").get_data(as_text=True)
    assert "Overdue" in dash

    # Closed stages never count as overdue.
    client.post(f"/applications/{aid}/stage", data={
        "csrf_token": csrf(client), "stage": "offer"})
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Follow-up overdue" not in detail

    # Due within 3 days reads as due-soon.
    soon = (date.today() + timedelta(days=2)).isoformat()
    aid2 = make_application(client, company="Lumen AI", next_follow_up=soon)
    detail = client.get(f"/applications/{aid2}").get_data(as_text=True)
    assert "Follow up soon" in detail


def test_per_user_isolation(client):
    signup(client)
    aid = make_application(client)
    client.post("/logout", data={"csrf_token": csrf(client)})
    signup(client, email="b@test.dev", name="User B")
    assert client.get(f"/applications/{aid}").status_code == 404
    r = client.post(f"/applications/{aid}/stage", data={
        "csrf_token": csrf(client), "stage": "offer"})
    assert r.status_code == 404
    board = client.get("/pipeline").get_data(as_text=True)
    assert "Helios Health" not in board


# -- matcher ------------------------------------------------------------------

FIXTURE_RESUME = """Data analyst with 3 years of experience. Python and SQL
daily; Pandas for analysis. Built Tableau dashboards. Ran A/B testing.
Git for version control. Cut reporting time by 80% for a team of 12."""

FIXTURE_JD = """Data Analyst role.
Requirements:
- SQL and Python with Pandas
- Tableau dashboards
- dbt and Snowflake experience
- A/B testing and statistics
- Docker is a plus
You will build dashboards and run A/B testing with stakeholders."""


def test_matcher_fixture():
    rep = matcher.match(FIXTURE_RESUME, FIXTURE_JD)
    matched = {m["skill"] for m in rep["matched"]}
    missing = {m["skill"] for m in rep["missing"]}
    assert {"SQL", "Python", "Pandas", "Tableau", "Dashboards",
            "A/B Testing"} <= matched
    assert {"dbt", "Snowflake", "Statistics", "Docker"} <= missing
    assert 30 <= rep["score"] <= 85
    # The top suggestion names a genuinely missing, weighted skill.
    assert any(s in rep["suggestions"][0]
               for s in ("dbt", "Snowflake", "Statistics", "Docker"))
    # Resume has numbers, so no quantification nag.
    assert not any("Quantify" in s for s in rep["suggestions"])


def test_matcher_perfect_and_empty():
    perfect = matcher.match(FIXTURE_JD, FIXTURE_JD)
    assert perfect["score"] >= 90
    empty = matcher.match("I like long walks.", FIXTURE_JD)
    assert empty["score"] < 20
    assert any("Quantify" in s for s in empty["suggestions"])


@pytest.mark.parametrize("text,skill", [
    ("Apache Spark", "Spark"),
    ("Apache Airflow", "Airflow"),
    ("Microsoft Azure", "Azure"),
    ("REST APIs", "REST APIs"),
])
def test_overlapping_aliases_count_once(text, skill):
    # "Apache Spark" matches both the "apache spark" and "spark"
    # aliases; one mention must count once, not twice.
    assert matcher.extract_skills(text) == {skill: 1}
    assert matcher.extract_skills(f"{text} and {text}")[skill] == 2


def test_matcher_questions():
    qs = matcher.likely_questions(FIXTURE_JD)
    assert 1 <= len(qs) <= 6
    assert any(q["skill"] == "SQL" for q in qs)


def test_match_flow_saves_report(client):
    signup(client)
    aid = make_application(client, jd_text=FIXTURE_JD)
    r = client.post("/match", data={
        "csrf_token": csrf(client), "resume_text": FIXTURE_RESUME,
        "jd_text": FIXTURE_JD, "application_id": str(aid)})
    assert r.status_code == 302
    report = client.get(r.headers["Location"]).get_data(as_text=True)
    assert "out of 100" in report
    assert "Snowflake" in report  # named as missing
    detail = client.get(f"/applications/{aid}").get_data(as_text=True)
    assert "Resume match scored" in detail


# -- stories / prep --------------------------------------------------------------

def test_story_crud_and_prep_relevance(client):
    signup(client)
    client.post("/stories", data={
        "csrf_token": csrf(client), "title": "SQL rescue",
        "situation": "Reports broke", "task": "Fix them",
        "action": "Rewrote the SQL", "result": "Saved 5 hours weekly",
        "skills": "SQL, data quality"})
    bank = client.get("/stories").get_data(as_text=True)
    assert "SQL rescue" in bank

    aid = make_application(client, jd_text=FIXTURE_JD)
    prep = client.get(f"/applications/{aid}/prep").get_data(as_text=True)
    assert "SQL rescue" in prep  # surfaced as relevant
    assert "window function" in prep  # SQL question generated

    # Checklist toggles.
    import db as dbmod
    conn = dbmod.get_db(client.application.config["DB_PATH"])
    cid = conn.execute(
        "SELECT id FROM prep_checklist WHERE application_id = ? ORDER BY sort",
        (aid,)).fetchone()[0]
    client.post(f"/applications/{aid}/checklist/{cid}",
                data={"csrf_token": csrf(client)})
    prep = client.get(f"/applications/{aid}/prep").get_data(as_text=True)
    assert "1 of 6 done" in prep

    sid = conn.execute("SELECT id FROM stories").fetchone()[0]
    client.post(f"/stories/{sid}/delete", data={"csrf_token": csrf(client)})
    bank = client.get("/stories").get_data(as_text=True)
    assert "SQL rescue" not in bank


def test_search_api(client):
    signup(client)
    make_application(client, company="Helios Health")
    r = client.get("/api/search?q=helios")
    data = r.get_json()
    assert any("Helios Health" in d["title"] for d in data)
    r = client.get("/api/search?q=dashboard")
    assert any(d["url"] == "/dashboard" for d in r.get_json())
