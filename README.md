# JOBJAB Backend — Job Matching API

Flask REST API powering the JOBJAB job matching platform. Handles authentication, job listings, applications, employer analytics, file uploads, and the v2 match scoring system.

## Live Services

- **Backend API:** https://jobjab-api.onrender.com
- **Frontend App:** https://jobjab-one.vercel.app

## Overview

This is the backend service for **JOBJAB**, a two-sided job matching platform connecting **Candidates** (job seekers) and **Employers** (recruiters/companies).

The API uses a modular Flask Blueprint architecture (`blueprints/`, `core/`, `services/`, `utils/`), PostgreSQL hosted on Supabase, Supabase Storage for media/documents, and `httpOnly` cookie-based JWT authentication.

## Features

### Authentication & Security
- User registration and login with `bcrypt` password hashing
- Dual-role support (`candidate` / `employer`) with `/api/auth/switch-role`
- JWT authentication stored in `httpOnly` cookies (`access_token`, `refresh_token`)
- Token refresh and logout with token blocklist (`core/token_blocklist.py`)
- JWT CSRF protection (`X-CSRF-Token`) and rate limiting via `Flask-Limiter`
- Type-safe environment validation on startup via `pydantic-settings` (`core/config.py`)
- Structured logging via `structlog` (`core/logging_config.py`)

### Job Management
- Public job listing retrieval (`GET /api/jobs`) with optional personalized match scores and caching (`SimpleCache`)
- Detailed job endpoint (`GET /api/jobs/<id>`) with automatic stat fallback (`services/job_fill_stats.py`)
- Employer endpoints for creating, updating, toggling status, and deleting job postings
- Application count and `expires_at` support

### Match Score v2 Algorithm (`services/match_score.py`)
Evaluates candidate-job fit using fixed weights and pre-normalized batch scoring:

$$\text{Overall Score} = (\text{Skills Match} \times 0.50) + (\text{Experience Match} \times 0.30) + (\text{Industry Match} \times 0.20)$$

- **Skills Match (50%):** Normalizes skills via `SKILL_ALIASES` (e.g., `js` → `javascript`, `k8s` → `kubernetes`) and expands parent/child relationships via `SKILL_HIERARCHY`.
- **Experience Match (30%):** Sums `end_date - start_date` across `user_experience` rows and compares against job level (`entry`: 0 yrs, `mid`: 2 yrs, `senior`: 5 yrs).
- **Industry Match (20%):** Exact match (100), related industry via `INDUSTRY_RELATED_V2` (75), neutral when missing (50), different industry (40), plus location bonus handling.

### Application Workflow & Employer Analytics
- Candidate application submission with full profile snapshot (skills, experience, education)
- Application status tracking (`interview_date`, `status_changed_at`)
- Employer applicant detail view, status updates, and cross-job applicant listing
- Employer analytics dashboard data, widget summaries, and CSV export

### File Storage (Supabase Storage)
- Uploads handled via Supabase Storage REST API (`services/supabase.py`)
- Three buckets: `avatars`, `resumes`, and `company-logos`
- Max upload size: **5 MB** (`MAX_CONTENT_LENGTH`)
- Automatic cleanup of previous files on replacement/deletion

## Technology Stack

- **Core:** Python 3.12+, Flask 3.0.0, Gunicorn 26.2.0
- **Config & Validation:** Pydantic 2.13, `pydantic-settings` 2.4
- **Database:** PostgreSQL (Supabase), SQLAlchemy 2.0.52 (with `text()` raw SQL), Flask-Migrate / Alembic, `psycopg2-binary`
- **Auth & Security:** Flask-JWT-Extended 4.6, `bcrypt` 5.0, Flask-Limiter 3.7, Flask-Cors 4.0, Bleach 6.1
- **Storage & HTTP:** Supabase Storage REST API via `requests`
- **Caching & Monitoring:** Flask-Caching (`SimpleCache`), Redis (optional rate limit / blocklist), `structlog`

## Project Structure

```text
backend/
├── app.py                     # Flask app entry point, extensions, CORS, error handlers
├── core/                      # Config, extensions, auth/JWT/cookie/CSRF/security helpers
│   ├── auth_utils.py
│   ├── config.py
│   ├── cookies.py
│   ├── extensions.py
│   ├── logging_config.py
│   ├── security.py
│   └── token_blocklist.py
├── blueprints/                # Modular route blueprints (12 registered in app.py)
│   ├── auth.py
│   ├── jobs.py
│   ├── profile.py
│   ├── skills.py
│   ├── applications.py
│   ├── favorites.py
│   ├── employer_jobs.py
│   ├── employer_applications.py
│   ├── employer_analytics.py
│   ├── employer_profile.py
│   ├── uploads.py
│   └── match.py
├── services/                  # Business logic & external integrations
│   ├── match_score.py
│   ├── job_fill_stats.py
│   ├── serializers.py
│   ├── supabase.py
│   └── users.py
├── utils/
│   └── files.py
├── tests/                     # Pytest suite (unit & integration)
├── scripts/
│   ├── generate_secrets.sh
│   └── heal_job_data.py       # Data healing CLI (python -m scripts.heal_job_data [--fix])
├── pytest.ini
├── requirements.txt
└── .env.example
```

## API Reference

### Authentication (`/api/auth`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/auth/register` | Register a new user account |
| `POST` | `/api/auth/login` | Authenticate user and set `httpOnly` JWT cookies |
| `POST` | `/api/auth/refresh` | Refresh access token |
| `POST` | `/api/auth/logout` | Clear auth cookies and revoke token |
| `GET` | `/api/auth/me` | Get current authenticated user info |
| `POST` | `/api/auth/switch-role` | Switch active role (`candidate` / `employer`) |

### Jobs & Match (`/api`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/jobs` | List jobs with optional personalized match scores |
| `GET` | `/api/jobs/<id>` | Retrieve detailed job information |
| `GET` | `/api/match-score/<job_id>` | Calculate standalone match score for a job |
| `GET` | `/api/skills` | Retrieve available skills for autocomplete |
| `GET` | `/api/_debug/cache` | Cache inspection endpoint |

### Profile, Favorites & Uploads (`/api`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/profile/<user_id>` | Retrieve basic profile information |
| `GET` | `/api/profile/<user_id>/full` | Retrieve complete profile (skills, experience, education) |
| `PUT` | `/api/profile/<user_id>` | Update user profile |
| `GET` | `/api/favorites` | Retrieve user's saved jobs |
| `POST` | `/api/favorites/toggle` | Save or unsave a job |
| `POST` | `/api/upload/resume` | Upload resume (PDF) to Supabase `resumes` bucket |
| `DELETE` | `/api/resume/<user_id>` | Delete existing resume |
| `POST` | `/api/upload/avatar` | Upload avatar to Supabase `avatars` bucket |
| `POST` | `/api/upload/company-logo` | Upload company logo to Supabase `company-logos` bucket |

### Applications (`/api`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/applications` | List applications |
| `GET` | `/api/applications/user/<user_id>` | List applications submitted by a user |
| `GET` | `/api/applications/<application_id>/detail` | Get detailed application information |
| `POST` | `/api/applications` | Submit a new job application |

### Employer (`/api/employer`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/employer/jobs` | List jobs posted by the authenticated employer |
| `POST` | `/api/employer/jobs` | Create a new job posting |
| `PUT` | `/api/employer/jobs/<job_id>` | Update an existing job posting |
| `DELETE` | `/api/employer/jobs/<job_id>` | Delete a job posting |
| `PATCH` | `/api/employer/jobs/<job_id>/status` | Update job posting status |
| `GET` | `/api/employer/jobs/<job_id>/applications` | List applicants for a specific job |
| `GET` | `/api/employer/applications/all` | List all applications across employer jobs |
| `GET` | `/api/employer/applications/<application_id>/detail` | View full applicant details |
| `PUT` | `/api/employer/applications/<application_id>/status` | Update application status |
| `GET` | `/api/employer/profile` | Get employer profile |
| `PUT` | `/api/employer/profile` | Update employer profile |
| `GET` | `/api/employer/analytics` | Get employer analytics metrics |
| `GET` | `/api/employer/analytics/widgets` | Get dashboard widget metrics |
| `GET` | `/api/employer/analytics/export` | Export analytics data |

## Getting Started

### Prerequisites
- Python 3.12+
- Supabase project (PostgreSQL database + Storage buckets: `avatars`, `resumes`, `company-logos`)

### Installation

```bash
git clone https://github.com/SUPAGORN0306/jobjab-backend.git
cd jobjab-backend
python -m venv venv

# Linux / macOS
source venv/bin/activate

# Windows
venv\Scripts\activate

pip install -r requirements.txt
```

### Configuration

Copy `.env.example` to `.env` and fill in your values (you can use `./scripts/generate_secrets.sh` to generate secrets):

```env
ENV=development
FLASK_APP=app.py
FLASK_DEBUG=1
PORT=5000

DATABASE_URL=postgresql://...
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_KEY=your_service_role_key

JWT_SECRET_KEY=your_32_plus_char_secret_key
JWT_ACCESS_TOKEN_EXPIRES_MINUTES=15
JWT_REFRESH_TOKEN_EXPIRES_DAYS=7
CSRF_TOKEN_EXPIRES_HOURS=24

REDIS_URL=memory://
CORS_ORIGINS=http://localhost:5173,https://jobjab-one.vercel.app
COOKIE_DOMAIN=
COOKIE_SECURE=0
RATELIMIT_ENABLED=1
LOG_LEVEL=INFO
LOG_FORMAT=console
```

### Running the Server

```bash
# Development
python app.py

# Production (WSGI)
gunicorn app:app
```

The API runs on `http://localhost:5000` by default.

### Running Tests

```bash
pytest
```

## Author

Supagorn — [@SUPAGORN0306](https://github.com/SUPAGORN0306)

## License

This project is licensed under the MIT License.
