"""Resume-vs-job-description matching engine.

Real computation, no hardcoded scores:
- A skill dictionary (canonical name -> aliases) is matched against both
  texts with word-boundary regexes.
- JD skills are weighted TF-IDF-style: mention frequency in the JD,
  boosted when the mention sits in a requirements/qualifications
  section (that is where employers say what actually matters).
- Score = 70% weighted skill coverage + 30% keyword coverage (the
  JD's top content terms found in the resume).
- Suggestions come from the weighted missing skills plus simple,
  checkable resume-quality signals (quantified bullets, action verbs).

Also generates likely interview questions from a JD's skills, keyed by
skill category with per-skill overrides for the common ones.
"""
import math
import re
from collections import Counter

# canonical skill -> (category, [aliases])
SKILLS = {
    # languages
    "Python": ("language", ["python"]),
    "SQL": ("language", ["sql"]),
    "R": ("language", ["r programming", "r language", "rstudio"]),
    "Java": ("language", ["java"]),
    "JavaScript": ("language", ["javascript", "js"]),
    "TypeScript": ("language", ["typescript"]),
    "Go": ("language", ["golang", "go programming"]),
    "Scala": ("language", ["scala"]),
    "C++": ("language", ["c++"]),
    "Bash": ("language", ["bash", "shell scripting"]),
    # data engineering
    "Pandas": ("data", ["pandas"]),
    "NumPy": ("data", ["numpy"]),
    "Spark": ("data", ["spark", "pyspark", "apache spark"]),
    "Airflow": ("data", ["airflow", "apache airflow"]),
    "dbt": ("data", ["dbt"]),
    "ETL": ("data", ["etl", "elt", "data pipelines", "data pipeline"]),
    "Data Modeling": ("data", ["data modeling", "dimensional modeling", "star schema"]),
    "Snowflake": ("data", ["snowflake"]),
    "BigQuery": ("data", ["bigquery"]),
    "Redshift": ("data", ["redshift"]),
    "PostgreSQL": ("data", ["postgresql", "postgres"]),
    "MySQL": ("data", ["mysql"]),
    "MongoDB": ("data", ["mongodb", "mongo"]),
    "Kafka": ("data", ["kafka"]),
    "Data Quality": ("data", ["data quality", "data validation", "data contracts"]),
    "A/B Testing": ("data", ["a/b testing", "ab testing", "experimentation"]),
    "Statistics": ("data", ["statistics", "statistical analysis", "hypothesis testing"]),
    # machine learning / AI
    "Machine Learning": ("ml", ["machine learning", "ml models", "predictive modeling"]),
    "Deep Learning": ("ml", ["deep learning", "neural networks"]),
    "scikit-learn": ("ml", ["scikit-learn", "sklearn"]),
    "TensorFlow": ("ml", ["tensorflow"]),
    "PyTorch": ("ml", ["pytorch"]),
    "NLP": ("ml", ["nlp", "natural language processing"]),
    "LLMs": ("ml", ["llm", "llms", "large language models", "gpt", "generative ai", "genai"]),
    "RAG": ("ml", ["rag", "retrieval-augmented", "retrieval augmented", "vector search"]),
    "MLOps": ("ml", ["mlops", "model deployment", "model monitoring"]),
    "Feature Engineering": ("ml", ["feature engineering"]),
    "Time Series": ("ml", ["time series", "forecasting"]),
    "Computer Vision": ("ml", ["computer vision", "image classification"]),
    "Prompt Engineering": ("ml", ["prompt engineering"]),
    "Model Evaluation": ("ml", ["model evaluation", "model validation", "cross-validation"]),
    # BI / analytics
    "Tableau": ("bi", ["tableau"]),
    "Power BI": ("bi", ["power bi", "powerbi"]),
    "Looker": ("bi", ["looker"]),
    "Excel": ("bi", ["excel", "spreadsheets"]),
    "Dashboards": ("bi", ["dashboards", "dashboarding", "data visualization", "visualization"]),
    "KPI Reporting": ("bi", ["kpi", "kpis", "metrics reporting", "business metrics"]),
    "Data Analysis": ("bi", ["data analysis", "data analytics", "exploratory analysis", "eda"]),
    # cloud / platform
    "AWS": ("cloud", ["aws", "amazon web services"]),
    "GCP": ("cloud", ["gcp", "google cloud"]),
    "Azure": ("cloud", ["azure", "microsoft azure"]),
    "Docker": ("cloud", ["docker", "containers"]),
    "Kubernetes": ("cloud", ["kubernetes", "k8s"]),
    "CI/CD": ("cloud", ["ci/cd", "continuous integration", "github actions"]),
    "Git": ("cloud", ["git", "github", "version control"]),
    "REST APIs": ("cloud", ["rest api", "rest apis", "apis", "api development"]),
    "Flask": ("cloud", ["flask"]),
    "FastAPI": ("cloud", ["fastapi"]),
    "Linux": ("cloud", ["linux", "unix"]),
    # process / soft
    "Stakeholder Communication": ("soft", ["stakeholders", "stakeholder management", "cross-functional"]),
    "Agile": ("soft", ["agile", "scrum", "sprint"]),
    "Project Management": ("soft", ["project management", "roadmap", "prioritization"]),
    "Mentoring": ("soft", ["mentoring", "mentorship", "coaching"]),
    "Technical Writing": ("soft", ["technical writing", "documentation"]),
    "Requirements Gathering": ("soft", ["requirements gathering", "business requirements"]),
}

STOPWORDS = set("""
a an and or the of to in for with on at by from as is are be will you your we our
this that it its into who what when where which while can may should would have has
had do does did not no yes if then than so such more most other some any all each
per via etc including include includes required requirements experience years year
work working team teams role job position candidate ideal strong ability skills skill
knowledge understanding using use used day days new help build building develop
development support ensure drive deliver across within about over under between
own present partner partners lead leading collaborate closely daily weekly monthly
responsibilities qualifications plus bonus preferred nice great excellent proven
track record passion passionate environment opportunity join looking seek seeking
""".split())

SECTION_BOOST_HEADERS = ("requirement", "qualification", "must have",
                         "what you'll need", "what you bring", "skills",
                         "experience", "responsibilities")


def _skill_pattern(aliases):
    # One pattern per skill, longest alias first, so a phrase like
    # "Apache Spark" matches once instead of hitting both the
    # "apache spark" and "spark" aliases. The lookarounds act as word
    # boundaries that still allow symbols inside aliases (c++, ci/cd).
    ordered = sorted(aliases, key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(?:"
                      + "|".join(re.escape(a) for a in ordered)
                      + r")(?![a-z0-9])")


_PATTERNS = {name: _skill_pattern(aliases)
             for name, (_cat, aliases) in SKILLS.items()}


def extract_skills(text):
    """Return {canonical skill: mention count} found in text."""
    low = " " + (text or "").lower() + " "
    found = {}
    for name, pat in _PATTERNS.items():
        count = len(pat.findall(low))
        if count:
            found[name] = count
    return found


def _boosted_text(jd):
    """The requirements-ish slice of the JD, for section weighting."""
    low = (jd or "").lower()
    best = ""
    for header in SECTION_BOOST_HEADERS:
        idx = low.find(header)
        if idx != -1:
            best = low[idx:idx + 1800]
            break
    return best


def jd_skill_weights(jd):
    """{skill: weight} — frequency, log-damped, boosted in requirement sections."""
    counts = extract_skills(jd)
    boosted = extract_skills(_boosted_text(jd))
    weights = {}
    for skill, n in counts.items():
        w = 1.0 + math.log1p(n)
        if skill in boosted:
            w *= 1.5
        weights[skill] = round(w, 3)
    return weights


def top_keywords(jd, limit=14):
    raw = jd or ""
    words = [w.rstrip(".") for w in
             re.findall(r"[a-z][a-z0-9+#.-]{2,}", raw.lower())]
    counts = Counter(w for w in words if w not in STOPWORDS and len(w) >= 3)
    # Drop proper nouns (company/product names): terms that only ever
    # appear capitalized in the posting are names, not keywords.
    capitalized_only = set()
    for token in re.findall(r"[A-Za-z][a-z0-9+#.-]{2,}", raw):
        if token[0].isupper() and token.lower() not in raw:
            capitalized_only.add(token.lower())
    return [w for w, _ in counts.most_common(limit * 2)
            if w not in capitalized_only][:limit]


def _has_numbers(text):
    return len(re.findall(r"\b\d+(\.\d+)?%?\b", text or "")) >= 3


def match(resume, jd):
    """Score a resume against a job description. Returns a report dict."""
    weights = jd_skill_weights(jd)
    jd_counts = extract_skills(jd)
    resume_skills = extract_skills(resume)
    total_w = sum(weights.values()) or 1.0

    matched, missing = [], []
    for skill, w in sorted(weights.items(), key=lambda kv: -kv[1]):
        row = {"skill": skill, "weight": w,
               "jd_mentions": jd_counts.get(skill, 0),
               "category": SKILLS[skill][0]}
        if skill in resume_skills:
            row["resume_mentions"] = resume_skills[skill]
            matched.append(row)
        else:
            missing.append(row)

    skill_score = sum(r["weight"] for r in matched) / total_w

    keywords = top_keywords(jd)
    resume_low = (resume or "").lower()
    kw_rows = [{"term": k, "covered": k in resume_low} for k in keywords]
    kw_cov = (sum(1 for r in kw_rows if r["covered"]) / len(kw_rows)
              if kw_rows else 0.0)

    score = round(100 * (0.7 * skill_score + 0.3 * kw_cov))

    suggestions = []
    for r in missing[:4]:
        n = r['jd_mentions']
        suggestions.append(
            f"Add {r['skill']} — the JD mentions it {n} "
            f"{'time' if n == 1 else 'times'} and it carries real "
            f"weight in this posting.")
    jd_cats = {SKILLS[s][0] for s in weights}
    resume_cats = {SKILLS[s][0] for s in resume_skills}
    for cat in sorted(jd_cats - resume_cats):
        suggestions.append(
            f"No {cat} skills on the resume, but this JD asks for them — "
            f"add a project or bullet that shows {cat} work.")
    if not _has_numbers(resume):
        suggestions.append(
            "Quantify your impact — this resume has almost no numbers. "
            "Add metrics (rows processed, time saved, accuracy gained).")
    uncovered = [r["term"] for r in kw_rows if not r["covered"]][:4]
    if uncovered:
        suggestions.append(
            "Mirror the JD's language where it's true: " +
            ", ".join(uncovered) + " appear in the posting but not your resume.")
    if score >= 75:
        suggestions.append(
            "Strong match — lead with the matched skills in your summary "
            "so a recruiter sees them in the first ten seconds.")
    elif score < 40:
        suggestions.append(
            "This is a stretch role on paper. Either tailor heavily "
            "(projects using the missing skills) or prioritize closer matches.")

    return {
        "score": score,
        "skill_score": round(skill_score, 3),
        "keyword_coverage": round(kw_cov, 3),
        "matched": matched,
        "missing": missing,
        "keywords": kw_rows,
        "suggestions": suggestions,
    }


# ----------------------------------------------------------------------
# Interview question generation
# ----------------------------------------------------------------------

CATEGORY_QUESTIONS = {
    "language": "Walk me through a tricky bug you found in {skill} code and how you isolated it.",
    "data": "How would you design a reliable {skill} workflow end to end, and where does it usually break?",
    "ml": "How do you know a {skill} approach is actually working — what do you measure, and what would make you change it?",
    "bi": "Tell me about a {skill} deliverable that changed a decision. How did you know it landed?",
    "cloud": "Describe how you'd ship and operate something with {skill} — what does your safety net look like?",
    "soft": "Give me an example of {skill} under pressure. What did you do when priorities collided?",
}

SKILL_QUESTIONS = {
    "SQL": "Write a query that finds each customer's second purchase — which window function do you reach for, and why?",
    "Python": "When does Python code get slow in a data pipeline, and what's your first move to fix it?",
    "A/B Testing": "An experiment shows a 2% lift with p=0.04. Ship it? What else do you check first?",
    "Machine Learning": "Your model's offline accuracy is great but production results disappoint. Where do you look first?",
    "LLMs": "How do you evaluate an LLM feature before shipping it, and how do you catch regressions?",
    "RAG": "Your RAG answers cite the wrong documents. How do you debug retrieval vs. generation?",
    "Statistics": "Explain a confidence interval to a product manager in two sentences.",
    "ETL": "A nightly pipeline silently dropped 10% of rows last week. How do you catch that next time?",
    "Dashboards": "A stakeholder says your dashboard is 'too much'. How do you decide what to cut?",
    "Stakeholder Communication": "Tell me about a time your analysis disagreed with a stakeholder's gut. What happened?",
}

GENERIC_QUESTIONS = [
    "Walk me through the project you're most proud of — what was hard about it?",
    "Tell me about a time you had to learn something fast to deliver. How did you approach it?",
    "What would you do in your first 30 days in this role?",
]


def likely_questions(jd, limit=6):
    """Template-driven likely questions from the JD's weighted skills."""
    weights = jd_skill_weights(jd)
    ranked = [s for s, _ in sorted(weights.items(), key=lambda kv: -kv[1])]
    questions, seen = [], set()
    for skill in ranked:
        if skill in SKILL_QUESTIONS:
            q = SKILL_QUESTIONS[skill]
        else:
            q = CATEGORY_QUESTIONS[SKILLS[skill][0]].format(skill=skill)
        if q not in seen:
            questions.append({"skill": skill, "question": q})
            seen.add(q)
        if len(questions) >= limit:
            break
    for q in GENERIC_QUESTIONS:
        if len(questions) >= limit:
            break
        questions.append({"skill": "General", "question": q})
    return questions
