"""
Root fixtures for all tests.

Initialization order:
1. Load .env.test (override .env so tests never touch production Supabase)
2. Import config settings (after env is set)
3. Import app and extensions, bootstrapping SQLite in-memory schema if needed
4. Reset state between tests
"""
import os
import sys
import tempfile
import uuid as _uuid
from datetime import datetime, timezone
from pathlib import Path

# Path setup to allow importing backend modules
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Environment setup (must run before importing config due to lru_cache)
from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env.test", override=True)

if os.getenv("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

if os.environ.get("DATABASE_URL") == "sqlite:///:memory:":
    _TMP_SQLITE_PATH = Path(tempfile.gettempdir()) / f"jobjab_pytest_{os.getpid()}.sqlite3"
    os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_SQLITE_PATH.as_posix()}"
else:
    _TMP_SQLITE_PATH = None

import pytest
from flask import Flask
from sqlalchemy import event, text


SQLITE_SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT,
        phone TEXT,
        location TEXT,
        bio TEXT,
        profile_image TEXT,
        industry TEXT,
        resume_url TEXT,
        resume_filename TEXT,
        created_at TIMESTAMP,
        updated_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_roles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        role TEXT NOT NULL,
        created_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS employer_profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE NOT NULL,
        company_name TEXT NOT NULL,
        industry TEXT,
        company_logo TEXT,
        company_size TEXT,
        website TEXT,
        location TEXT,
        description TEXT,
        created_at TIMESTAMP,
        updated_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        skill_name TEXT NOT NULL,
        skill_level TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_experience (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        job_title TEXT,
        company_name TEXT,
        location TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN DEFAULT 0,
        description TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_education (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        institution TEXT,
        degree TEXT,
        field_of_study TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN DEFAULT 0,
        gpa REAL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS job_market_data (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_title TEXT NOT NULL,
        company_name TEXT NOT NULL,
        location TEXT,
        employment_type TEXT,
        experience_level TEXT,
        salary_min INTEGER,
        salary_max INTEGER,
        skills_required TEXT,
        industry TEXT,
        company_size TEXT,
        about_role TEXT,
        responsibilities TEXT,
        requirements TEXT,
        team_size INTEGER,
        visa_sponsorship TEXT,
        posted_ago TEXT,
        status TEXT DEFAULT 'active',
        posted_by_user_id INTEGER,
        posted_date TIMESTAMP,
        expires_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS applications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        job_id INTEGER NOT NULL,
        full_name TEXT,
        email TEXT,
        phone TEXT,
        location TEXT,
        resume_filename TEXT,
        resume_url TEXT,
        cover_letter TEXT,
        status TEXT DEFAULT 'applied',
        interview_date TIMESTAMP,
        status_changed_at TIMESTAMP,
        notes TEXT,
        applied_date TIMESTAMP,
        updated_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS application_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_id INTEGER NOT NULL,
        skill_name TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS application_experiences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_id INTEGER NOT NULL,
        job_title TEXT,
        company_name TEXT,
        location TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN DEFAULT 0,
        description TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS application_educations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_id INTEGER NOT NULL,
        institution TEXT,
        degree TEXT,
        field_of_study TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN DEFAULT 0,
        gpa REAL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS favorites (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        job_id INTEGER NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# Session-scoped fixtures (created once per test session)

@pytest.fixture(scope="session")
def app() -> Flask:
    """
    Create a session-scoped Flask app for testing.
    Uses TEST_DATABASE_URL with rate limiter and CSRF disabled.
    """
    from app import app as flask_app
    from core.extensions import db

    flask_app.config["TESTING"] = True
    flask_app.config["WTF_CSRF_ENABLED"] = False
    flask_app.config["RATELIMIT_ENABLED"] = False
    flask_app.config["JWT_COOKIE_CSRF_PROTECT"] = False
    flask_app.config["SERVER_NAME"] = "localhost"

    with flask_app.app_context():
        engine_url = str(db.engine.url)
        if "supabase.co" in engine_url:
            raise RuntimeError(
                "Refusing to run destructive test suite against a live Supabase database."
            )

        if engine_url.startswith("sqlite"):
            @event.listens_for(db.engine, "connect")
            def _register_sqlite_functions(dbapi_conn, _conn_record):
                dbapi_conn.create_function("NOW", 0, _now_iso)

            with db.engine.begin() as conn:
                conn.connection.dbapi_connection.create_function("NOW", 0, _now_iso)
                for ddl in SQLITE_SCHEMA_STATEMENTS:
                    conn.execute(text(ddl))

    yield flask_app

    if _TMP_SQLITE_PATH is not None:
        with flask_app.app_context():
            db.engine.dispose()
        _TMP_SQLITE_PATH.unlink(missing_ok=True)


@pytest.fixture(scope="session")
def client(app):
    """Flask test client (session-scoped)."""
    return app.test_client()


# Function-scoped fixtures (reset for each test)

@pytest.fixture(autouse=True)
def _disable_limiter(app):
    """Disable rate limiter and clear cache for all tests."""
    from core.extensions import cache, limiter

    limiter.enabled = False
    cache.clear()
    yield
    cache.clear()
    limiter.enabled = True


@pytest.fixture(autouse=True)
def _fast_bcrypt(monkeypatch):
    """
    Lower BCRYPT_ROUNDS to 4 to speed up tests (from ~250ms to ~4ms).
    Note: test_security.py::test_bcrypt_default_rounds_is_12 verifies the production value of 12.
    """
    from core import security

    monkeypatch.setattr(security, "BCRYPT_ROUNDS", 4)
    yield


@pytest.fixture(autouse=True)
def _reset_blocklist():
    """Reset the token blocklist between tests (module-level singleton)."""
    from core import token_blocklist

    old_backend = token_blocklist._backend
    token_blocklist._backend = token_blocklist._MemoryBackend()
    yield
    token_blocklist._backend = old_backend


@pytest.fixture(autouse=True)
def _clean_db(app):
    """Clean up test-created rows from tables between tests."""
    from core.extensions import db

    yield

    with app.app_context():
        engine_url = str(db.engine.url)
        if "supabase.co" in engine_url:
            return
        try:
            for table in [
                "application_educations",
                "application_experiences",
                "application_skills",
                "applications",
                "favorites",
                "employer_profiles",
                "user_education",
                "user_experience",
                "user_skills",
                "user_roles",
                "users",
                "job_market_data",
            ]:
                db.session.execute(text(f"DELETE FROM {table}"))
            db.session.commit()
        except Exception:
            db.session.rollback()
        finally:
            db.session.remove()


@pytest.fixture(autouse=True)
def _clear_client_cookies(client):
    """Clear Flask test_client cookies between tests."""
    yield
    try:
        client._cookies.clear()
    except AttributeError:
        try:
            client.cookie_jar.clear()
        except AttributeError:
            pass


# Helper fixtures

@pytest.fixture
def app_ctx(app):
    """App context for direct database queries."""
    with app.app_context():
        yield


@pytest.fixture
def db_session(app):
    """Database session for tests that query directly."""
    from core.extensions import db

    with app.app_context():
        yield db.session
        db.session.rollback()


# Factory fixtures

@pytest.fixture
def make_user(app):
    """Create a user in the database and return {id, email, username, password, role}."""
    from core.extensions import db
    from core.security import hash_password

    def _make(
        email=None,
        password="TestPass123",
        role="candidate",
        full_name="Test User",
        company_name=None,
        industry=None,
    ):
        email = email or f"test-{_uuid.uuid4().hex[:8]}@test.local"
        username = f"user_{_uuid.uuid4().hex[:8]}"
        pw_hash = hash_password(password)

        with app.app_context():
            result = db.session.execute(
                text("""
                    INSERT INTO users
                        (username, email, password_hash, full_name, created_at, updated_at)
                    VALUES
                        (:username, :email, :pw, :fn, NOW(), NOW())
                    RETURNING id
                """),
                {
                    "username": username,
                    "email": email,
                    "pw": pw_hash,
                    "fn": full_name,
                },
            )
            user_id = result.scalar()

            db.session.execute(
                text("""
                    INSERT INTO user_roles (user_id, role, created_at)
                    VALUES (:uid, :role, NOW())
                """),
                {"uid": user_id, "role": role},
            )

            if role == "employer":
                db.session.execute(
                    text("""
                        INSERT INTO employer_profiles
                            (user_id, company_name, industry, created_at, updated_at)
                        VALUES (:uid, :cn, :ind, NOW(), NOW())
                    """),
                    {
                        "uid": user_id,
                        "cn": company_name or f"Test Co {user_id}",
                        "ind": industry or "tech",
                    },
                )

            db.session.commit()

        return {
            "id": user_id,
            "email": email,
            "username": username,
            "password": password,
            "role": role,
        }

    return _make


@pytest.fixture
def login(app, client):
    """Log in a user and return the response."""
    def _login(user):
        response = client.post(
            "/api/auth/login",
            json={"email": user["email"], "password": user["password"]},
        )
        assert response.status_code == 200, f"Login failed: {response.get_json()}"
        return response

    return _login


@pytest.fixture
def make_job(app, make_user):
    """Create a job in the database and return the job dict."""
    from core.extensions import db

    def _make(employer=None, **kwargs):
        if employer is None:
            employer = make_user(role="employer")

        defaults = {
            "job_title": "Data Scientist",
            "company_name": "Test Co",
            "location": "Bangkok",
            "employment_type": "Full-time",
            "experience_level": "Mid",
            "salary_min": 50000,
            "salary_max": 100000,
            "skills_required": "Python, SQL",
            "industry": "tech",
            "company_size": "Mid",
            "about_role": "Test role",
            "responsibilities": "Test",
            "requirements": "Test",
        }
        defaults.update(kwargs)

        with app.app_context():
            result = db.session.execute(
                text("""
                    INSERT INTO job_market_data (
                        job_title, company_name, location,
                        employment_type, experience_level,
                        salary_min, salary_max,
                        skills_required,
                        industry, company_size,
                        about_role, responsibilities, requirements,
                        posted_by_user_id, posted_date
                    ) VALUES (
                        :job_title, :company_name, :location,
                        :employment_type, :experience_level,
                        :salary_min, :salary_max,
                        :skills_required,
                        :industry, :company_size,
                        :about_role, :responsibilities, :requirements,
                        :employer_id, NOW()
                    )
                    RETURNING id
                """),
                {**defaults, "employer_id": employer["id"]},
            )
            job_id = result.scalar()
            db.session.commit()

        return {"id": job_id, "employer": employer, **defaults}

    return _make


@pytest.fixture
def make_application(app, make_user, make_job):
    """Create an application in the database."""
    from core.extensions import db

    def _make(user=None, job=None, **kwargs):
        if user is None:
            user = make_user(role="candidate")
        if job is None:
            job = make_job()

        defaults = {
            "full_name": "Test User",
            "email": user["email"],
            "phone": "0891234567",
            "location": "Bangkok",
            "resume_filename": "resume.pdf",
            "resume_url": "https://xxx.supabase.co/storage/v1/object/public/resumes/r.pdf",
            "cover_letter": "Test cover",
            "status": "applied",
        }
        defaults.update(kwargs)

        with app.app_context():
            result = db.session.execute(
                text("""
                    INSERT INTO applications (
                        user_id, job_id, full_name, email, phone, location,
                        resume_filename, resume_url, cover_letter, status, applied_date
                    ) VALUES (
                        :user_id, :job_id, :full_name, :email, :phone, :location,
                        :resume_filename, :resume_url, :cover_letter, :status, NOW()
                    )
                    RETURNING id
                """),
                {**defaults, "user_id": user["id"], "job_id": job["id"]},
            )
            app_id = result.scalar()
            db.session.commit()

        return {"id": app_id, "user": user, "job": job, **defaults}

    return _make
