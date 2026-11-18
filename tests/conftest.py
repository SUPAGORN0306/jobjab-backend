"""
Root fixtures for all tests.

Initialization order:
1. Load .env.test (override .env)
2. Import config settings (after env is set)
3. Import app and extensions
4. Reset state between tests
"""
import os
import sys
from pathlib import Path

# Path setup to allow importing backend modules
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Environment setup (must run before importing config due to lru_cache)
from dotenv import load_dotenv

# Load .env first so TEST_DATABASE_URL is available
load_dotenv(BACKEND_DIR / ".env")
# Load .env.test to override settings for tests
load_dotenv(BACKEND_DIR / ".env.test", override=True)

# Use TEST_DATABASE_URL instead of DATABASE_URL for tests
if os.getenv("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

# Imports (only after environment setup)
import pytest
from flask import Flask


# Session-scoped fixtures (created once per test session)

@pytest.fixture(scope="session")
def app() -> Flask:
    """
    Create a session-scoped Flask app for testing.
    Uses TEST_DATABASE_URL with rate limiter and CSRF disabled.
    """
    # Lazy import after environment variables are set
    from app import app as flask_app

    # Override config for testing
    flask_app.config["TESTING"] = True
    flask_app.config["WTF_CSRF_ENABLED"] = False
    flask_app.config["RATELIMIT_ENABLED"] = False
    flask_app.config["JWT_COOKIE_CSRF_PROTECT"] = False
    flask_app.config["SERVER_NAME"] = "localhost"

    yield flask_app


@pytest.fixture(scope="session")
def client(app):
    """Flask test client (session-scoped)"""
    return app.test_client()


# Function-scoped fixtures (reset for each test)

@pytest.fixture(autouse=True)
def _disable_limiter(app):
    """Disable rate limiter for all tests (autouse)."""
    from core.extensions import limiter
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture(autouse=True)
def _fast_bcrypt(monkeypatch):
    """
    Lower BCRYPT_ROUNDS to 4 to speed up tests (from ~250ms to ~4ms).
    Note: test_security.py::test_bcrypt_default_rounds verifies the production value of 12.
    """
    from core import security
    monkeypatch.setattr(security, "BCRYPT_ROUNDS", 4)  # Faster hashing for tests only
    yield


@pytest.fixture(autouse=True)
def _reset_blocklist():
    """Reset the token blocklist between tests (module-level singleton)."""
    from core import token_blocklist

    # Save previous backend
    old_backend = token_blocklist._backend

    # Create a fresh memory backend
    token_blocklist._backend = token_blocklist._MemoryBackend()

    yield

    # Restore previous backend
    token_blocklist._backend = old_backend


@pytest.fixture(autouse=True)
def _clean_db(app):
    """
    Clean up test-created rows from tables between tests.
    """
    from core.extensions import db
    from sqlalchemy import text

    yield  # Test executes here

    # Post-test cleanup using DELETE (faster than TRUNCATE)
    with app.app_context():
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


# Clear cookies between tests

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


# Layer 2: factory fixtures

import uuid as _uuid


@pytest.fixture
def make_user(app):
    """Create a user in the database and return {id, email, username, password, role}."""
    from core.extensions import db
    from sqlalchemy import text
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
    from sqlalchemy import text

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
    from sqlalchemy import text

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


# Clear cookies between tests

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


# Auto-skip integration tests when using SQLite (no tables)
def pytest_collection_modifyitems(config, items):
    """
    Skip tests that require a real database when running against SQLite in-memory.

    Usage:
    - Mark tests with @pytest.mark.integration
    - Or mark an entire class or module
    - If DATABASE_URL starts with sqlite, matching tests are skipped automatically
    """
    import os
    db_url = os.environ.get("DATABASE_URL", "")
    
    if db_url.startswith("sqlite"):
        skip_reason = (
            "Integration tests require a real DB (SQLite in-memory has no tables). "
            "TODO: migrate to Docker Postgres or Supabase test instance."
        )
        skip_marker = pytest.mark.skip(reason=skip_reason)
        
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip_marker)
