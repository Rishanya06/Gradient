# GRADIENT
### Unified Campus Engagement & Career Platform

**From Potential to Possibility.**

GRADIENT is a campus engagement and career management platform connecting students, recruiters and placement administrators.

## Technology Stack

- Python and Flask
- Flask-Login authentication
- Flask-WTF CSRF protection
- Flask-SQLAlchemy and SQLAlchemy
- SQLite database
- Bootstrap 5, HTML, CSS and JavaScript
- Pytest

## User Portals

### Student Portal
- Student registration and authentication
- Academic and professional profile
- Project and experience portfolio
- Resume upload and download
- Recruitment opportunity discovery
- Eligibility checking
- Job and internship applications
- Application tracking
- Interview and recruitment calendar
- Assessments and achievements
- Skill Passport and skill verification
- Campus events and feedback
- Recruitment progress tracking

### Company Portal
- Company registration
- Administrator verification
- Company profile management
- Recruitment opportunity management
- Applicant management
- Student portfolio discovery
- Resume access for authorised applications
- Application status management
- Interview scheduling
- Recruitment rounds
- Candidate evaluations
- Recruiter notes and cover letters

### Administrator Portal
- Company verification and rejection
- Recruitment opportunity moderation
- Student and company management
- Placement analytics
- Assessment management
- Campus event management
- Achievement management
- Skill evidence verification
- Recruitment monitoring

## Local Setup

### 1. Open the project

```bash
cd /workspaces/Gradient
```

### 2. Activate the virtual environment

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and configure a strong local SECRET_KEY.

Do not commit `.env` or expose production credentials.

### 5. Initialise the database

```bash
flask --app run.py init-db
```

This command creates missing database tables and the SRMIST institution record. It does not reset an existing database.

### 6. Start the application

```bash
python run.py
```

Open port 5000 in the GitHub Codespaces Ports panel.

### 7. Health check

Visit:

```text
/health
```

A healthy application returns a JSON status response.

## Administrator Setup

Create an administrator through the interactive CLI:

```bash
flask --app run.py create-admin
```

Follow the prompts. Use a strong password.

## Database Migration

The application includes a non-destructive migration command for application document fields:

```bash
flask --app run.py migrate-application-documents
```

Back up the database before production migrations.

## Testing

Run:

```bash
python -m compileall -q app tests
python -m pytest -q
git diff --check
```

## Production Deployment

Set the following environment variables:

```text
GRADIENT_ENV=production
SECRET_KEY=<strong-random-secret>
DATABASE_URL=<production-database-url>
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Start with Gunicorn:

```bash
gunicorn --workers 2 --bind 0.0.0.0:5000 run:app
```

Use HTTPS through a production reverse proxy. Configure persistent database storage, private upload storage, backups and appropriate database migrations.

Never enable Flask debug mode in production.

## Security

- Password hashing
- Login authentication
- Role-based access
- CSRF protection
- Institution-level isolation
- Recruiter verification
- Resource ownership checks
- Private resume storage
- PDF file validation
- Upload size restrictions
- Secure session cookie settings
- Production secret-key enforcement

## Initial Institution

SRM Institute of Science and Technology

Institution code: `SRMIST`

Initial registration email domain: `srmist.edu.in`

The architecture is designed to support additional institutions.

---

**GRADIENT — From Potential to Possibility.**


## Free Render Demonstration

See [RENDER_DEMO.md](RENDER_DEMO.md) before deploying.
This free deployment uses temporary local storage and is not
suitable for real student or recruiter data.
