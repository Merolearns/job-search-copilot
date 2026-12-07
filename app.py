"""Job Search Copilot — a personal job-search command center.

Pipeline tracking with a Kanban board and activity timelines, a real
resume-vs-JD match scorer, and per-role interview prep. Flask + SQLite,
session auth with per-user isolation, CSRF-protected forms.
Run: python app.py  →  http://127.0.0.1:5006
"""
import json
import os
import secrets
from datetime import date, timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as dbmod
import matcher
from seed import DEMO_EMAIL, seed_demo

STAGE_LABELS = {
    "saved": "Saved", "applied": "Applied", "screening": "Screening",
    "interview": "Interview", "offer": "Offer", "rejected": "Rejected",
    "withdrawn": "Withdrawn",
}
STAGE_COLORS = {
    "saved": "#8b93a7", "applied": "#6ea8fe", "screening": "#f5b14c",
    "interview": "#a78bfa", "offer": "#3ee6a8", "rejected": "#f26d6d",
    "withdrawn": "#7d8a82",
}


def money_k(value):
    if value is None:
        return ""
    return f"${value // 1000}k"


def create_app(db_path=None, testing=False):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get(
        "JOB_COPILOT_SECRET", "dev-secret-change-me")
    app.config["DB_PATH"] = str(db_path or dbmod.DB_PATH)
    app.config["TESTING"] = testing
    app.jinja_env.filters["money_k"] = money_k

    dbmod.init_db(app.config["DB_PATH"])
    if not testing:
        conn = dbmod.get_db(app.config["DB_PATH"])
        seed_demo(conn)
        conn.close()

    # -- request plumbing -------------------------------------------------
    @app.before_request
    def load_user():
        g.conn = dbmod.get_db(app.config["DB_PATH"])
        g.user = None
        uid = session.get("user_id")
        if uid:
            g.user = g.conn.execute(
                "SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if request.method == "POST":
            token = session.get("csrf_token", "")
            sent = request.form.get("csrf_token", "")
            if not token or not secrets.compare_digest(token, sent):
                abort(400, "Bad CSRF token — reload the page and retry.")

    @app.teardown_appcontext
    def close_db(_exc):
        conn = getattr(g, "conn", None)
        if conn is not None:
            conn.close()

    @app.context_processor
    def inject():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        ctx = {"csrf_token": session["csrf_token"], "user": g.user,
               "stage_labels": STAGE_LABELS, "stage_colors": STAGE_COLORS}
        if g.user:
            overdue = g.conn.execute(
                """SELECT COUNT(*) FROM applications
                   WHERE user_id = ? AND next_follow_up IS NOT NULL
                     AND next_follow_up < date('now')
                     AND stage IN ('saved','applied','screening','interview')""",
                (g.user["id"],)).fetchone()[0]
            active = g.conn.execute(
                """SELECT COUNT(*) FROM applications
                   WHERE user_id = ? AND stage IN
                     ('saved','applied','screening','interview')""",
                (g.user["id"],)).fetchone()[0]
            ctx.update({"sidebar_overdue": overdue, "sidebar_active": active})
        return ctx

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    # -- helpers ------------------------------------------------------------
    def get_application(aid):
        row = g.conn.execute(
            "SELECT * FROM applications WHERE id = ? AND user_id = ?",
            (aid, g.user["id"])).fetchone()
        if row is None:
            abort(404)
        return row

    def log_activity(aid, kind, detail):
        g.conn.execute(
            "INSERT INTO activity (application_id, kind, detail) VALUES (?, ?, ?)",
            (aid, kind, detail))

    def follow_up_status(row):
        """'overdue' | 'due-soon' | 'scheduled' | None for an application row."""
        if not row["next_follow_up"] or row["stage"] in dbmod.CLOSED_STAGES:
            return None
        today = date.today().isoformat()
        soon = (date.today() + timedelta(days=3)).isoformat()
        if row["next_follow_up"] < today:
            return "overdue"
        if row["next_follow_up"] <= soon:
            return "due-soon"
        return "scheduled"

    def decorate(row):
        d = dict(row)
        d["fu_status"] = follow_up_status(row)
        return d

    def parse_int(text):
        text = (text or "").strip().replace("$", "").replace(",", "")
        if not text:
            return None
        try:
            return int(float(text))
        except ValueError:
            return None

    def latest_match(aid):
        return g.conn.execute(
            """SELECT * FROM match_reports WHERE application_id = ?
               ORDER BY created_at DESC, id DESC LIMIT 1""", (aid,)).fetchone()

    # -- auth -----------------------------------------------------------------
    @app.route("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.route("/favicon.ico")
    def favicon():
        return app.send_static_file("favicon.svg")

    @app.errorhandler(404)
    def page_not_found(_err):
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("404.html"), 500

    @app.route("/")
    def index():
        return redirect(url_for("dashboard" if g.user else "login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = g.conn.execute(
                "SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and check_password_hash(
                    user["password_hash"], request.form.get("password", "")):
                session["user_id"] = user["id"]
                return redirect(url_for("dashboard"))
            flash("Email or password didn't match.", "error")
        return render_template("login.html")

    @app.route("/demo", methods=["POST"])
    def demo_login():
        user = g.conn.execute(
            "SELECT * FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone()
        if user is None:
            flash("Demo data isn't seeded on this install.", "error")
            return redirect(url_for("login"))
        session["user_id"] = user["id"]
        return redirect(url_for("dashboard"))

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if not name or "@" not in email or len(password) < 8:
                flash("Name, a valid email, and a password of 8+ characters, please.", "error")
            elif g.conn.execute("SELECT 1 FROM users WHERE email = ?",
                                (email,)).fetchone():
                flash("That email already has an account — log in instead.", "error")
            else:
                cur = g.conn.execute(
                    "INSERT INTO users (email, name, password_hash) VALUES (?, ?, ?)",
                    (email, name, generate_password_hash(password, method="pbkdf2:sha256")))
                g.conn.commit()
                session["user_id"] = cur.lastrowid
                return redirect(url_for("dashboard"))
        return render_template("signup.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # -- dashboard --------------------------------------------------------------
    @app.route("/dashboard")
    @login_required
    def dashboard():
        uid = g.user["id"]
        apps = [decorate(r) for r in g.conn.execute(
            "SELECT * FROM applications WHERE user_id = ?", (uid,))]
        funnel = {s: sum(1 for a in apps if a["stage"] == s)
                  for s in dbmod.STAGES}
        applied_or_later = [a for a in apps if a["stage"] != "saved"]
        responded = [a for a in apps if a["stage"] in
                     ("screening", "interview", "offer")]
        response_rate = (round(100 * len(responded) / len(applied_or_later))
                         if applied_or_later else 0)
        interviews = funnel["interview"] + funnel["offer"]

        # Applications per week, last 8 weeks (by date_applied, else created).
        weeks = []
        today = date.today()
        for i in range(7, -1, -1):
            start = today - timedelta(days=today.weekday() + 7 * i)
            end = start + timedelta(days=6)
            n = sum(1 for a in apps
                    if start.isoformat() <= (a["date_applied"] or a["created_at"][:10]) <= end.isoformat())
            weeks.append({"label": start.strftime("%b %d"), "count": n})

        upcoming = sorted(
            (a for a in apps if a["fu_status"] in ("overdue", "due-soon")),
            key=lambda a: a["next_follow_up"])
        recent = g.conn.execute(
            """SELECT act.*, a.company, a.role, a.id AS app_id
               FROM activity act JOIN applications a ON a.id = act.application_id
               WHERE a.user_id = ? ORDER BY act.created_at DESC, act.id DESC
               LIMIT 8""", (uid,)).fetchall()
        best_match = g.conn.execute(
            """SELECT m.*, a.company FROM match_reports m
               LEFT JOIN applications a ON a.id = m.application_id
               WHERE m.user_id = ? ORDER BY m.score DESC LIMIT 1""",
            (uid,)).fetchone()

        from datetime import datetime
        h = datetime.now().hour
        greeting = ("Good morning" if h < 12 else
                    "Good afternoon" if h < 18 else "Good evening")
        first_name = g.user["name"].split()[0]

        return render_template(
            "dashboard.html", funnel=funnel, apps=apps,
            total=len(apps), active=sum(funnel[s] for s in dbmod.ACTIVE_STAGES),
            interviews=interviews, offers=funnel["offer"],
            response_rate=response_rate, weeks=weeks, upcoming=upcoming,
            recent=recent, best_match=best_match,
            greeting=greeting, first_name=first_name)

    # -- pipeline / applications --------------------------------------------------
    @app.route("/pipeline")
    @login_required
    def pipeline():
        rows = [decorate(r) for r in g.conn.execute(
            """SELECT * FROM applications WHERE user_id = ?
               ORDER BY updated_at DESC""", (g.user["id"],))]
        board = {s: [a for a in rows if a["stage"] == s] for s in dbmod.STAGES}
        matches = {}
        for a in rows:
            m = latest_match(a["id"])
            if m:
                matches[a["id"]] = m["score"]
        return render_template("pipeline.html", board=board, matches=matches,
                               total=len(rows))

    @app.route("/applications")
    @login_required
    def applications():
        stage = request.args.get("stage", "")
        q = request.args.get("q", "").strip()
        rows = [decorate(r) for r in g.conn.execute(
            """SELECT * FROM applications WHERE user_id = ?
               ORDER BY updated_at DESC""", (g.user["id"],))]
        if stage in dbmod.STAGES:
            rows = [a for a in rows if a["stage"] == stage]
        if q:
            ql = q.lower()
            rows = [a for a in rows if ql in a["company"].lower()
                    or ql in a["role"].lower()]
        matches = {}
        for a in rows:
            m = latest_match(a["id"])
            if m:
                matches[a["id"]] = m["score"]
        return render_template("applications.html", apps=rows, matches=matches,
                               stage=stage, q=q)

    @app.route("/applications/new", methods=["GET", "POST"])
    @login_required
    def new_application():
        if request.method == "POST":
            company = request.form.get("company", "").strip()
            role = request.form.get("role", "").strip()
            if not company or not role:
                flash("Company and role are required.", "error")
                return render_template("new_application.html")
            stage = request.form.get("stage", "saved")
            if stage not in dbmod.STAGES:
                stage = "saved"
            date_applied = request.form.get("date_applied") or None
            if stage != "saved" and not date_applied:
                date_applied = date.today().isoformat()
            cur = g.conn.execute(
                """INSERT INTO applications
                   (user_id, company, role, location, salary_min, salary_max,
                    job_url, source, stage, date_applied, next_follow_up,
                    notes, jd_text)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (g.user["id"], company, role,
                 request.form.get("location", "").strip(),
                 parse_int(request.form.get("salary_min")),
                 parse_int(request.form.get("salary_max")),
                 request.form.get("job_url", "").strip(),
                 request.form.get("source", "").strip(),
                 stage, date_applied,
                 request.form.get("next_follow_up") or None,
                 request.form.get("notes", "").strip(),
                 request.form.get("jd_text", "").strip()))
            aid = cur.lastrowid
            log_activity(aid, "created", f"Added at stage {STAGE_LABELS[stage]}")
            for sort, label in enumerate(dbmod.DEFAULT_CHECKLIST):
                g.conn.execute(
                    "INSERT INTO prep_checklist (application_id, label, sort) "
                    "VALUES (?, ?, ?)", (aid, label, sort))
            g.conn.commit()
            flash(f"{company} added to your pipeline.", "ok")
            return redirect(url_for("application_detail", aid=aid))
        return render_template("new_application.html")

    @app.route("/applications/<int:aid>")
    @login_required
    def application_detail(aid):
        app_row = get_application(aid)
        timeline = g.conn.execute(
            """SELECT * FROM activity WHERE application_id = ?
               ORDER BY created_at DESC, id DESC""", (aid,)).fetchall()
        reports = g.conn.execute(
            """SELECT * FROM match_reports WHERE application_id = ?
               ORDER BY created_at DESC, id DESC""", (aid,)).fetchall()
        checklist = g.conn.execute(
            "SELECT * FROM prep_checklist WHERE application_id = ? ORDER BY sort",
            (aid,)).fetchall()
        return render_template(
            "application_detail.html", a=decorate(app_row),
            timeline=timeline, reports=reports, checklist=checklist,
            checklist_done=sum(1 for c in checklist if c["done"]))

    @app.route("/applications/<int:aid>/stage", methods=["POST"])
    @login_required
    def move_stage(aid):
        app_row = get_application(aid)
        new_stage = request.form.get("stage", "")
        if new_stage not in dbmod.STAGES:
            abort(400)
        old = app_row["stage"]
        if new_stage != old:
            date_applied = app_row["date_applied"]
            if new_stage != "saved" and not date_applied:
                date_applied = date.today().isoformat()
            g.conn.execute(
                """UPDATE applications SET stage = ?, date_applied = ?,
                   updated_at = datetime('now') WHERE id = ?""",
                (new_stage, date_applied, aid))
            log_activity(aid, "stage",
                         f"{STAGE_LABELS[old]} → {STAGE_LABELS[new_stage]}")
            g.conn.commit()
            flash(f"{app_row['company']} moved to {STAGE_LABELS[new_stage]}.", "ok")
        nxt = request.form.get("next", "")
        if nxt == "pipeline":
            return redirect(url_for("pipeline"))
        return redirect(url_for("application_detail", aid=aid))

    @app.route("/applications/<int:aid>/edit", methods=["POST"])
    @login_required
    def edit_application(aid):
        get_application(aid)
        g.conn.execute(
            """UPDATE applications SET company = ?, role = ?, location = ?,
               salary_min = ?, salary_max = ?, job_url = ?, source = ?,
               date_applied = ?, notes = ?, jd_text = ?,
               updated_at = datetime('now') WHERE id = ?""",
            (request.form.get("company", "").strip(),
             request.form.get("role", "").strip(),
             request.form.get("location", "").strip(),
             parse_int(request.form.get("salary_min")),
             parse_int(request.form.get("salary_max")),
             request.form.get("job_url", "").strip(),
             request.form.get("source", "").strip(),
             request.form.get("date_applied") or None,
             request.form.get("notes", "").strip(),
             request.form.get("jd_text", "").strip(), aid))
        g.conn.commit()
        flash("Application updated.", "ok")
        return redirect(url_for("application_detail", aid=aid))

    @app.route("/applications/<int:aid>/follow-up", methods=["POST"])
    @login_required
    def set_follow_up(aid):
        get_application(aid)
        when = request.form.get("next_follow_up") or None
        g.conn.execute(
            "UPDATE applications SET next_follow_up = ?, updated_at = datetime('now') WHERE id = ?",
            (when, aid))
        log_activity(aid, "follow_up",
                     f"Follow-up set for {when}" if when else "Follow-up cleared")
        g.conn.commit()
        flash("Follow-up updated.", "ok")
        return redirect(url_for("application_detail", aid=aid))

    @app.route("/applications/<int:aid>/note", methods=["POST"])
    @login_required
    def add_note(aid):
        get_application(aid)
        note = request.form.get("note", "").strip()
        if note:
            log_activity(aid, "note", note)
            g.conn.commit()
        return redirect(url_for("application_detail", aid=aid))

    @app.route("/applications/<int:aid>/delete", methods=["POST"])
    @login_required
    def delete_application(aid):
        app_row = get_application(aid)
        g.conn.execute("DELETE FROM activity WHERE application_id = ?", (aid,))
        g.conn.execute("DELETE FROM prep_checklist WHERE application_id = ?", (aid,))
        g.conn.execute("UPDATE match_reports SET application_id = NULL WHERE application_id = ?", (aid,))
        g.conn.execute("DELETE FROM applications WHERE id = ?", (aid,))
        g.conn.commit()
        flash(f"{app_row['company']} removed.", "ok")
        return redirect(url_for("applications"))

    # -- resume matcher -------------------------------------------------------------
    @app.route("/match", methods=["GET", "POST"])
    @login_required
    def match_page():
        uid = g.user["id"]
        resumes = g.conn.execute(
            "SELECT * FROM resumes WHERE user_id = ? ORDER BY is_default DESC, id",
            (uid,)).fetchall()
        apps = g.conn.execute(
            """SELECT id, company, role FROM applications WHERE user_id = ?
               ORDER BY updated_at DESC""", (uid,)).fetchall()
        reports = g.conn.execute(
            """SELECT m.*, a.company FROM match_reports m
               LEFT JOIN applications a ON a.id = m.application_id
               WHERE m.user_id = ? ORDER BY m.created_at DESC, m.id DESC
               LIMIT 10""", (uid,)).fetchall()
        prefill_app = request.args.get("app", type=int)
        prefill_jd = ""
        if prefill_app:
            row = g.conn.execute(
                "SELECT jd_text FROM applications WHERE id = ? AND user_id = ?",
                (prefill_app, uid)).fetchone()
            if row:
                prefill_jd = row["jd_text"]

        if request.method == "POST":
            resume_text = request.form.get("resume_text", "").strip()
            resume_title = "Pasted resume"
            rid = request.form.get("resume_id", type=int)
            if rid:
                r = g.conn.execute(
                    "SELECT * FROM resumes WHERE id = ? AND user_id = ?",
                    (rid, uid)).fetchone()
                if r:
                    resume_text, resume_title = r["body"], r["title"]
            jd = request.form.get("jd_text", "").strip()
            if not resume_text or not jd:
                flash("Paste both a resume and a job description.", "error")
                return redirect(url_for("match_page"))
            rep = matcher.match(resume_text, jd)
            app_id = request.form.get("application_id", type=int) or None
            if app_id:
                get_application(app_id)  # isolation check
            cur = g.conn.execute(
                """INSERT INTO match_reports
                   (user_id, application_id, resume_title, score, skill_score,
                    keyword_coverage, matched_json, missing_json,
                    keywords_json, suggestions_json, jd_excerpt)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (uid, app_id, resume_title, rep["score"], rep["skill_score"],
                 rep["keyword_coverage"], json.dumps(rep["matched"]),
                 json.dumps(rep["missing"]), json.dumps(rep["keywords"]),
                 json.dumps(rep["suggestions"]), jd[:280]))
            if app_id:
                log_activity(app_id, "match",
                             f"Resume match scored {rep['score']}/100")
                g.conn.execute(
                    "UPDATE applications SET jd_text = CASE WHEN jd_text = '' THEN ? ELSE jd_text END WHERE id = ?",
                    (jd, app_id))
            g.conn.commit()
            return redirect(url_for("match_report", mid=cur.lastrowid))

        return render_template("match.html", resumes=resumes, apps=apps,
                               reports=reports, prefill_app=prefill_app,
                               prefill_jd=prefill_jd)

    @app.route("/match/<int:mid>")
    @login_required
    def match_report(mid):
        rep = g.conn.execute(
            """SELECT m.*, a.company, a.role FROM match_reports m
               LEFT JOIN applications a ON a.id = m.application_id
               WHERE m.id = ? AND m.user_id = ?""",
            (mid, g.user["id"])).fetchone()
        if rep is None:
            abort(404)
        return render_template(
            "match_report.html", rep=rep,
            matched=json.loads(rep["matched_json"]),
            missing=json.loads(rep["missing_json"]),
            keywords=json.loads(rep["keywords_json"]),
            suggestions=json.loads(rep["suggestions_json"]))

    # -- resumes ---------------------------------------------------------------------
    @app.route("/resumes", methods=["GET", "POST"])
    @login_required
    def resumes_page():
        uid = g.user["id"]
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            body = request.form.get("body", "").strip()
            if title and body:
                make_default = 1 if request.form.get("is_default") else 0
                if make_default:
                    g.conn.execute(
                        "UPDATE resumes SET is_default = 0 WHERE user_id = ?", (uid,))
                g.conn.execute(
                    "INSERT INTO resumes (user_id, title, body, is_default) VALUES (?, ?, ?, ?)",
                    (uid, title, body, make_default))
                g.conn.commit()
                flash("Resume saved.", "ok")
            else:
                flash("Title and resume text are required.", "error")
            return redirect(url_for("resumes_page"))
        resumes = g.conn.execute(
            "SELECT * FROM resumes WHERE user_id = ? ORDER BY is_default DESC, id",
            (uid,)).fetchall()
        return render_template("resumes.html", resumes=resumes)

    @app.route("/resumes/<int:rid>/default", methods=["POST"])
    @login_required
    def resume_default(rid):
        g.conn.execute("UPDATE resumes SET is_default = 0 WHERE user_id = ?",
                       (g.user["id"],))
        g.conn.execute(
            "UPDATE resumes SET is_default = 1 WHERE id = ? AND user_id = ?",
            (rid, g.user["id"]))
        g.conn.commit()
        return redirect(url_for("resumes_page"))

    @app.route("/resumes/<int:rid>/delete", methods=["POST"])
    @login_required
    def resume_delete(rid):
        g.conn.execute("DELETE FROM resumes WHERE id = ? AND user_id = ?",
                       (rid, g.user["id"]))
        g.conn.commit()
        flash("Resume deleted.", "ok")
        return redirect(url_for("resumes_page"))

    # -- interview prep ---------------------------------------------------------------
    @app.route("/applications/<int:aid>/prep")
    @login_required
    def prep_page(aid):
        app_row = get_application(aid)
        jd = app_row["jd_text"]
        questions = matcher.likely_questions(jd) if jd else matcher.likely_questions("")
        jd_skills = set(matcher.extract_skills(jd).keys()) if jd else set()
        stories = g.conn.execute(
            "SELECT * FROM stories WHERE user_id = ? ORDER BY id",
            (g.user["id"],)).fetchall()
        relevant, other = [], []
        for s in stories:
            tags = {t.strip().lower() for t in s["skills"].split(",") if t.strip()}
            hit = bool(tags & {k.lower() for k in jd_skills})
            (relevant if hit else other).append(s)
        checklist = g.conn.execute(
            "SELECT * FROM prep_checklist WHERE application_id = ? ORDER BY sort",
            (aid,)).fetchall()
        rep = latest_match(aid)
        return render_template(
            "prep.html", a=decorate(app_row), questions=questions,
            relevant=relevant, other=other, checklist=checklist,
            checklist_done=sum(1 for c in checklist if c["done"]),
            rep=rep)

    @app.route("/applications/<int:aid>/checklist/<int:cid>", methods=["POST"])
    @login_required
    def toggle_checklist(aid, cid):
        get_application(aid)
        g.conn.execute(
            "UPDATE prep_checklist SET done = 1 - done WHERE id = ? AND application_id = ?",
            (cid, aid))
        g.conn.commit()
        return redirect(url_for("prep_page", aid=aid))

    @app.route("/stories", methods=["GET", "POST"])
    @login_required
    def stories_page():
        uid = g.user["id"]
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            if not title:
                flash("Give the story a title.", "error")
            else:
                g.conn.execute(
                    """INSERT INTO stories
                       (user_id, title, situation, task, action, result, skills)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (uid, title,
                     request.form.get("situation", "").strip(),
                     request.form.get("task", "").strip(),
                     request.form.get("action", "").strip(),
                     request.form.get("result", "").strip(),
                     request.form.get("skills", "").strip()))
                g.conn.commit()
                flash("Story added to your bank.", "ok")
            return redirect(url_for("stories_page"))
        stories = g.conn.execute(
            "SELECT * FROM stories WHERE user_id = ? ORDER BY id",
            (uid,)).fetchall()
        return render_template("stories.html", stories=stories)

    @app.route("/stories/<int:sid>/edit", methods=["POST"])
    @login_required
    def story_edit(sid):
        g.conn.execute(
            """UPDATE stories SET title = ?, situation = ?, task = ?,
               action = ?, result = ?, skills = ?
               WHERE id = ? AND user_id = ?""",
            (request.form.get("title", "").strip(),
             request.form.get("situation", "").strip(),
             request.form.get("task", "").strip(),
             request.form.get("action", "").strip(),
             request.form.get("result", "").strip(),
             request.form.get("skills", "").strip(),
             sid, g.user["id"]))
        g.conn.commit()
        flash("Story updated.", "ok")
        return redirect(url_for("stories_page"))

    @app.route("/stories/<int:sid>/delete", methods=["POST"])
    @login_required
    def story_delete(sid):
        g.conn.execute("DELETE FROM stories WHERE id = ? AND user_id = ?",
                       (sid, g.user["id"]))
        g.conn.commit()
        flash("Story deleted.", "ok")
        return redirect(url_for("stories_page"))

    # -- settings / search --------------------------------------------------------------
    @app.route("/settings")
    @login_required
    def settings():
        counts = {
            "applications": g.conn.execute(
                "SELECT COUNT(*) FROM applications WHERE user_id = ?",
                (g.user["id"],)).fetchone()[0],
            "resumes": g.conn.execute(
                "SELECT COUNT(*) FROM resumes WHERE user_id = ?",
                (g.user["id"],)).fetchone()[0],
            "stories": g.conn.execute(
                "SELECT COUNT(*) FROM stories WHERE user_id = ?",
                (g.user["id"],)).fetchone()[0],
            "reports": g.conn.execute(
                "SELECT COUNT(*) FROM match_reports WHERE user_id = ?",
                (g.user["id"],)).fetchone()[0],
        }
        return render_template("settings.html", counts=counts)

    @app.route("/settings/name", methods=["POST"])
    @login_required
    def settings_name():
        name = request.form.get("name", "").strip()
        if name:
            g.conn.execute("UPDATE users SET name = ? WHERE id = ?",
                           (name, g.user["id"]))
            g.conn.commit()
            flash("Name updated.", "ok")
        return redirect(url_for("settings"))

    @app.route("/api/search")
    @login_required
    def api_search():
        q = request.args.get("q", "").strip().lower()
        if not q:
            return jsonify([])
        results = []
        pages = [("Dashboard", "/dashboard", "Page"),
                 ("Pipeline board", "/pipeline", "Page"),
                 ("Applications", "/applications", "Page"),
                 ("Resume match", "/match", "Page"),
                 ("Resumes", "/resumes", "Page"),
                 ("Story bank", "/stories", "Page"),
                 ("Settings", "/settings", "Page")]
        for title, url, sub in pages:
            if q in title.lower():
                results.append({"title": title, "url": url, "sub": sub})
        rows = g.conn.execute(
            """SELECT id, company, role, stage FROM applications
               WHERE user_id = ? AND (lower(company) LIKE ? OR lower(role) LIKE ?)
               ORDER BY updated_at DESC LIMIT 8""",
            (g.user["id"], f"%{q}%", f"%{q}%")).fetchall()
        for r in rows:
            results.append({
                "title": f"{r['company']} — {r['role']}",
                "url": f"/applications/{r['id']}",
                "sub": STAGE_LABELS[r["stage"]]})
        srows = g.conn.execute(
            """SELECT id, title FROM stories WHERE user_id = ?
               AND lower(title) LIKE ? LIMIT 4""",
            (g.user["id"], f"%{q}%")).fetchall()
        for r in srows:
            results.append({"title": r["title"], "url": "/stories",
                            "sub": "STAR story"})
        return jsonify(results[:12])

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5006, debug=False)
