import pytest

from app import create_app
from app.extensions import db
from app.models import CompanyProfile, Institution, User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False


@pytest.fixture
def app():
    application = create_app(TestConfig)

    with application.app_context():
        db.create_all()

        institution = Institution(
            name="SRM Institute of Science and Technology",
            code="SRMIST",
        )
        db.session.add(institution)
        db.session.flush()

        student = User(
            full_name="Demo Student",
            email="student@example.com",
            role="student",
            institution_id=institution.id,
        )
        student.set_password("StudentDemo123!")

        db.session.add(student)
        db.session.commit()

        yield application

        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json["status"] == "healthy"
    assert response.json["application"] == "GRADIENT"


def test_login_page_loads(client):
    response = client.get("/login")

    assert response.status_code == 200
    assert b"GRADIENT" in response.data


def test_student_can_login_and_access_dashboard(client):
    response = client.post(
        "/login",
        data={
            "email": "student@example.com",
            "password": "StudentDemo123!",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Student portal" in response.data


def test_invalid_password_is_rejected(client):
    response = client.post(
        "/login",
        data={
            "email": "student@example.com",
            "password": "wrong-password",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Invalid email or password" in response.data


def test_dashboard_requires_login(client):
    response = client.get("/dashboard")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_password_is_hashed(app):
    with app.app_context():
        user = User.query.filter_by(email="student@example.com").first()

        assert user.password_hash != "StudentDemo123!"
        assert user.check_password("StudentDemo123!")
        assert not user.check_password("incorrect")


def test_registration_page_loads(client):
    response = client.get("/register")

    assert response.status_code == 200
    assert b"Student" in response.data
    assert b"Company" in response.data


def test_student_registration_creates_account_and_profile(client, app):
    response = client.post(
        "/register/student",
        data={
            "full_name": "New Student",
            "email": "newstudent@example.com",
            "password": "StudentPass123!",
            "confirm_password": "StudentPass123!",
            "register_number": "RA2026001",
            "department": "ECE",
            "programme": "B.Tech",
            "academic_year": "Third Year",
            "graduation_year": "2028",
            "cgpa": "8.65",
            "active_backlogs": "0",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Student portal" in response.data

    with app.app_context():
        user = User.query.filter_by(
            email="newstudent@example.com"
        ).first()

        assert user is not None
        assert user.role == "student"
        assert user.student_profile is not None
        assert user.student_profile.department == "ECE"
        assert user.student_profile.cgpa == 8.65


def test_company_registration_starts_pending(client, app):
    response = client.post(
        "/register/company",
        data={
            "full_name": "Recruiter Contact",
            "email": "recruiter@example.com",
            "password": "CompanyPass123!",
            "confirm_password": "CompanyPass123!",
            "company_name": "Example Technologies",
            "website": "https://example.com",
            "industry": "Technology",
            "description": "A demonstration company.",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Verification in progress" in response.data

    with app.app_context():
        user = User.query.filter_by(
            email="recruiter@example.com"
        ).first()

        assert user is not None
        assert user.role == "company"
        assert user.company_profile.verification_status == "pending"


def test_student_registration_rejects_password_mismatch(client):
    response = client.post(
        "/register/student",
        data={
            "full_name": "Mismatch Student",
            "email": "mismatch@example.com",
            "password": "StudentPass123!",
            "confirm_password": "DifferentPass123!",
            "register_number": "RA2026002",
            "department": "ECE",
            "programme": "B.Tech",
            "academic_year": "Third Year",
            "graduation_year": "2028",
            "cgpa": "8.0",
            "active_backlogs": "0",
        },
    )

    assert response.status_code == 200
    assert b"passwords do not match" in response.data


def test_student_registration_rejects_duplicate_email(client):
    response = client.post(
        "/register/student",
        data={
            "full_name": "Duplicate Student",
            "email": "student@example.com",
            "password": "StudentPass123!",
            "confirm_password": "StudentPass123!",
            "register_number": "RA2026003",
            "department": "ECE",
            "programme": "B.Tech",
            "academic_year": "Third Year",
            "graduation_year": "2028",
            "cgpa": "8.0",
            "active_backlogs": "0",
        },
    )

    assert response.status_code == 200
    assert b"already exists" in response.data


def test_admin_registration_is_not_public(client):
    response = client.get("/register/admin")

    assert response.status_code == 404


def test_student_cannot_access_admin_dashboard(client):
    client.post(
        "/login",
        data={
            "email": "student@example.com",
            "password": "StudentDemo123!",
        },
    )

    response = client.get("/admin/dashboard")

    assert response.status_code == 403


def test_anonymous_user_cannot_access_admin_dashboard(client):
    response = client.get("/admin/dashboard")

    assert response.status_code == 302


def test_pending_company_cannot_access_verified_portal(client, app):
    with app.app_context():
        institution = Institution.query.filter_by(code="SRMIST").first()

        user = User(
            full_name="Pending Recruiter",
            email="pending@example.com",
            role="company",
            institution_id=institution.id,
        )
        user.set_password("CompanyPass123!")

        db.session.add(user)
        db.session.flush()

        profile = CompanyProfile(
            user_id=user.id,
            company_name="Pending Technologies",
            industry="Technology",
            verification_status="pending",
        )
        db.session.add(profile)
        db.session.commit()

    client.post(
        "/login",
        data={
            "email": "pending@example.com",
            "password": "CompanyPass123!",
        },
    )

    response = client.get("/dashboard", follow_redirects=True)

    assert response.status_code == 200
    assert b"Verification in progress" in response.data


def test_admin_can_approve_company(client, app):
    with app.app_context():
        institution = Institution.query.filter_by(code="SRMIST").first()

        admin = User(
            full_name="Demo Administrator",
            email="admin-test@example.com",
            role="admin",
            institution_id=institution.id,
        )
        admin.set_password("AdminDemoPass123!")

        company_user = User(
            full_name="Demo Recruiter",
            email="company-test@example.com",
            role="company",
            institution_id=institution.id,
        )
        company_user.set_password("CompanyDemoPass123!")

        db.session.add_all([admin, company_user])
        db.session.flush()

        company = CompanyProfile(
            user_id=company_user.id,
            company_name="Approval Test Company",
            industry="Technology",
            verification_status="pending",
        )
        db.session.add(company)
        db.session.commit()

        company_id = company.id

    client.post(
        "/login",
        data={
            "email": "admin-test@example.com",
            "password": "AdminDemoPass123!",
        },
    )

    response = client.post(
        f"/admin/companies/{company_id}/approve",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"has been approved" in response.data

    with app.app_context():
        company = db.session.get(CompanyProfile, company_id)
        assert company.verification_status == "verified"


def test_admin_can_reject_company(client, app):
    with app.app_context():
        institution = Institution.query.filter_by(code="SRMIST").first()

        admin = User(
            full_name="Reject Test Admin",
            email="reject-admin@example.com",
            role="admin",
            institution_id=institution.id,
        )
        admin.set_password("AdminDemoPass123!")

        company_user = User(
            full_name="Reject Test Recruiter",
            email="reject-company@example.com",
            role="company",
            institution_id=institution.id,
        )
        company_user.set_password("CompanyDemoPass123!")

        db.session.add_all([admin, company_user])
        db.session.flush()

        company = CompanyProfile(
            user_id=company_user.id,
            company_name="Rejection Test Company",
            industry="Technology",
            verification_status="pending",
        )
        db.session.add(company)
        db.session.commit()

        company_id = company.id

    client.post(
        "/login",
        data={
            "email": "reject-admin@example.com",
            "password": "AdminDemoPass123!",
        },
    )

    response = client.post(
        f"/admin/companies/{company_id}/reject",
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        company = db.session.get(CompanyProfile, company_id)
        assert company.verification_status == "rejected"
