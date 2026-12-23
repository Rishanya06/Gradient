import io
from pathlib import Path
import pytest
from datetime import date, timedelta, timezone
from types import SimpleNamespace

from app import create_app
from app.extensions import db
from app.student.routes import (
    calculate_skill_match,
    evaluate_opportunity_eligibility,
)
from app.models import (
    CompanyProfile,
    Institution,
    StudentExperience,
    StudentProfile,
    StudentProject,
    RecruitmentOpportunity,
    StudentApplication,
    User,
)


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


# ---------------------------------------------------------
# STUDENT PORTFOLIO TEST HELPERS
# ---------------------------------------------------------

def create_test_student_profile(app, email="student@example.com"):
    """Create a student profile for an existing or new test user."""
    with app.app_context():
        user = User.query.filter_by(email=email).first()

        if user is None:
            institution = Institution.query.filter_by(code="SRMIST").first()
            user = User(
                full_name="Second Demo Student",
                email=email,
                role="student",
                institution_id=institution.id,
            )
            user.set_password("StudentDemo123!")
            db.session.add(user)
            db.session.flush()

        profile = StudentProfile.query.filter_by(user_id=user.id).first()

        if profile is None:
            profile = StudentProfile(user_id=user.id)
            db.session.add(profile)
            db.session.commit()

        return profile.id


def login_test_student(client, email="student@example.com"):
    return client.post(
        "/login",
        data={
            "email": email,
            "password": "StudentDemo123!",
        },
        follow_redirects=True,
    )


# ---------------------------------------------------------
# PROJECT PORTFOLIO TESTS
# ---------------------------------------------------------

def test_student_can_create_edit_and_delete_project(client, app):
    profile_id = create_test_student_profile(app)

    login_test_student(client)

    response = client.post(
        "/student/projects/new",
        data={
            "title": "Gesture Controlled Robotic Arm",
            "description": "An assistive robotic arm project.",
            "technologies": "Python, STM32, Machine Learning",
            "project_url": "https://github.com/example/project",
            "start_date": "2026-01-01",
            "end_date": "2026-06-01",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Gesture Controlled Robotic Arm" in response.data

    with app.app_context():
        project = StudentProject.query.filter_by(
            student_profile_id=profile_id
        ).first()

        assert project is not None
        assert project.title == "Gesture Controlled Robotic Arm"
        project_id = project.id

    response = client.post(
        f"/student/projects/{project_id}/edit",
        data={
            "title": "Updated Robotic Arm Project",
            "description": "Updated project description.",
            "technologies": "Python, STM32",
            "project_url": "https://github.com/example/updated",
            "start_date": "2026-01-01",
            "end_date": "2026-07-01",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Updated Robotic Arm Project" in response.data

    with app.app_context():
        project = db.session.get(StudentProject, project_id)
        assert project.title == "Updated Robotic Arm Project"

    response = client.post(
        f"/student/projects/{project_id}/delete",
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(StudentProject, project_id) is None


def test_project_rejects_non_https_url(client, app):
    create_test_student_profile(app)
    login_test_student(client)

    response = client.post(
        "/student/projects/new",
        data={
            "title": "Invalid Link Project",
            "description": "Testing URL validation.",
            "technologies": "Python",
            "project_url": "http://example.com/project",
            "start_date": "",
            "end_date": "",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Project links must use HTTPS" in response.data

    with app.app_context():
        assert StudentProject.query.filter_by(
            title="Invalid Link Project"
        ).first() is None


# ---------------------------------------------------------
# EXPERIENCE PORTFOLIO TESTS
# ---------------------------------------------------------

def test_student_can_create_edit_and_delete_experience(client, app):
    profile_id = create_test_student_profile(app)

    login_test_student(client)

    response = client.post(
        "/student/experience/new",
        data={
            "role": "Software Development Intern",
            "organization": "Example Technologies",
            "description": "Worked on web application testing.",
            "employment_type": "Internship",
            "start_date": "2026-05-01",
            "end_date": "2026-07-01",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Software Development Intern" in response.data

    with app.app_context():
        experience = StudentExperience.query.filter_by(
            student_profile_id=profile_id
        ).first()

        assert experience is not None
        assert experience.organization == "Example Technologies"
        experience_id = experience.id

    response = client.post(
        f"/student/experience/{experience_id}/edit",
        data={
            "role": "Full Stack Development Intern",
            "organization": "Example Technologies",
            "description": "Updated internship responsibilities.",
            "employment_type": "Internship",
            "start_date": "2026-05-01",
            "end_date": "2026-08-01",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Full Stack Development Intern" in response.data

    with app.app_context():
        experience = db.session.get(StudentExperience, experience_id)
        assert experience.role == "Full Stack Development Intern"

    response = client.post(
        f"/student/experience/{experience_id}/delete",
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(StudentExperience, experience_id) is None


def test_current_experience_does_not_require_end_date(client, app):
    profile_id = create_test_student_profile(app)
    login_test_student(client)

    response = client.post(
        "/student/experience/new",
        data={
            "role": "Research Intern",
            "organization": "Research Lab",
            "description": "Currently working.",
            "employment_type": "Internship",
            "start_date": "2026-09-01",
            "end_date": "",
            "currently_working": "on",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        experience = StudentExperience.query.filter_by(
            student_profile_id=profile_id
        ).first()

        assert experience is not None
        assert experience.currently_working is True
        assert experience.end_date is None


# ---------------------------------------------------------
# PORTFOLIO OWNERSHIP AND ACCESS CONTROL TESTS
# ---------------------------------------------------------

def test_student_cannot_access_another_students_portfolio_records(
    client, app
):
    owner_profile_id = create_test_student_profile(app)
    create_test_student_profile(app, "secondstudent@example.com")

    with app.app_context():
        project = StudentProject(
            student_profile_id=owner_profile_id,
            title="Private Ownership Test Project",
        )

        experience = StudentExperience(
            student_profile_id=owner_profile_id,
            role="Test Intern",
            organization="Test Organization",
        )

        db.session.add_all([project, experience])
        db.session.commit()

        project_id = project.id
        experience_id = experience.id

    login_test_student(client, "secondstudent@example.com")

    # Another student must not view or edit the owner's project.
    response = client.get(
        f"/student/projects/{project_id}/edit"
    )
    assert response.status_code == 404

    # Another student must not delete the owner's project.
    response = client.post(
        f"/student/projects/{project_id}/delete"
    )
    assert response.status_code == 404

    # Another student must not view or edit the owner's experience.
    response = client.get(
        f"/student/experience/{experience_id}/edit"
    )
    assert response.status_code == 404

    # Another student must not delete the owner's experience.
    response = client.post(
        f"/student/experience/{experience_id}/delete"
    )
    assert response.status_code == 404

    with app.app_context():
        assert db.session.get(StudentProject, project_id) is not None
        assert db.session.get(StudentExperience, experience_id) is not None


def test_anonymous_users_cannot_access_student_portfolio(client):
    for route in (
        "/student/projects",
        "/student/projects/new",
        "/student/experience",
        "/student/experience/new",
    ):
        response = client.get(route)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


# Student opportunity eligibility and skill matching tests

def test_student_meets_all_mandatory_opportunity_criteria():
    profile = SimpleNamespace(
        department="ECE",
        graduation_year=2028,
        cgpa=8.65,
        active_backlogs=0,
        details=SimpleNamespace(technical_skills="Python, Verilog"),
    )

    opportunity = SimpleNamespace(
        eligible_departments="ECE",
        eligible_graduation_years="2028",
        min_cgpa=8.0,
        max_active_backlogs=0,
    )

    result = evaluate_opportunity_eligibility(profile, opportunity)

    assert result["eligible"] is True
    assert result["failed_count"] == 0


def test_student_fails_mandatory_opportunity_criteria():
    profile = SimpleNamespace(
        department="ECE",
        graduation_year=2028,
        cgpa=8.65,
        active_backlogs=0,
        details=SimpleNamespace(technical_skills="Python, Verilog"),
    )

    opportunity = SimpleNamespace(
        eligible_departments="CSE",
        eligible_graduation_years="2028",
        min_cgpa=9.0,
        max_active_backlogs=0,
    )

    result = evaluate_opportunity_eligibility(profile, opportunity)

    assert result["eligible"] is False
    assert result["failed_count"] == 2


def test_skill_match_is_independent_of_mandatory_eligibility():
    profile = SimpleNamespace(
        department="ECE",
        graduation_year=2028,
        cgpa=8.65,
        active_backlogs=0,
        details=SimpleNamespace(technical_skills="Python, SQL"),
    )

    opportunity = SimpleNamespace(
        eligible_departments="ECE",
        eligible_graduation_years="2028",
        min_cgpa=8.0,
        max_active_backlogs=0,
        required_skills="Python, Verilog",
        preferred_skills="SQL",
    )

    eligibility = evaluate_opportunity_eligibility(profile, opportunity)
    skills = calculate_skill_match(profile, opportunity)

    assert eligibility["eligible"] is True
    assert skills["score"] == 67
    assert "python" in skills["matched_required"]
    assert "verilog" in skills["missing_required"]
    assert "sql" in skills["matched_preferred"]


# Department abbreviation and full-name matching tests

@pytest.mark.parametrize(
    "student_department,recruiter_department",
    [
        ("ECE", "Electronics and Communication"),
        ("Electronics and Communication Engineering", "ECE"),
        ("electronics & communication engineering", "ece"),
        ("CSE", "Computer Science and Engineering"),
        ("Computer Science and Engineering", "CSE"),
        ("EEE", "Electrical and Electronics Engineering"),
        ("IT", "Information Technology"),
        ("Mechanical Engineering", "MECH"),
        ("Civil", "Civil Engineering"),
    ],
)
def test_department_abbreviations_match_full_names(
    student_department,
    recruiter_department,
):
    profile = SimpleNamespace(
        department=student_department,
        graduation_year=2028,
        cgpa=8.65,
        active_backlogs=0,
        details=None,
    )

    opportunity = SimpleNamespace(
        eligible_departments=recruiter_department,
        eligible_graduation_years="2028",
        min_cgpa=8.0,
        max_active_backlogs=0,
    )

    result = evaluate_opportunity_eligibility(profile, opportunity)

    assert result["eligible"] is True
    assert result["failed_count"] == 0


@pytest.mark.parametrize(
    "student_department,recruiter_department",
    [
        ("ECE", "EEE"),
        ("EEE", "ECE"),
        ("CSE", "ECE"),
        ("Mechanical Engineering", "Civil Engineering"),
    ],
)
def test_different_departments_are_not_matched(
    student_department,
    recruiter_department,
):
    profile = SimpleNamespace(
        department=student_department,
        graduation_year=2028,
        cgpa=8.65,
        active_backlogs=0,
        details=None,
    )

    opportunity = SimpleNamespace(
        eligible_departments=recruiter_department,
        eligible_graduation_years="2028",
        min_cgpa=8.0,
        max_active_backlogs=0,
    )

    result = evaluate_opportunity_eligibility(profile, opportunity)

    assert result["eligible"] is False
    assert result["failed_count"] == 1


# End-to-end student application and recruiter workflow tests

def _create_recruitment_test_data():
    institution = Institution.query.filter_by(code="SRMIST").first()
    student_user = User.query.filter_by(email="student@example.com").first()

    student_profile = StudentProfile(
        user_id=student_user.id,
        register_number="TEST2028",
        department="ECE",
        programme="B.Tech",
        academic_year="Third Year",
        graduation_year=2028,
        cgpa=8.65,
        active_backlogs=0,
    )
    db.session.add(student_profile)
    db.session.flush()

    company_user = User(
        full_name="Verified Recruiter",
        email="recruiter@example.com",
        role="company",
        institution_id=institution.id,
        account_status="active",
    )
    company_user.set_password("RecruiterDemo123!")

    second_company_user = User(
        full_name="Another Recruiter",
        email="another@example.com",
        role="company",
        institution_id=institution.id,
        account_status="active",
    )
    second_company_user.set_password("AnotherDemo123!")

    db.session.add_all([company_user, second_company_user])
    db.session.flush()

    company = CompanyProfile(
        user_id=company_user.id,
        company_name="Demo Technologies",
        verification_status="verified",
    )
    second_company = CompanyProfile(
        user_id=second_company_user.id,
        company_name="Other Technologies",
        verification_status="verified",
    )
    db.session.add_all([company, second_company])
    db.session.flush()

    opportunity = RecruitmentOpportunity(
        company_profile_id=company.id,
        title="Graduate Software Engineer",
        description="Entry-level engineering opportunity.",
        role_type="full_time",
        work_mode="onsite",
        application_deadline=date.today() + timedelta(days=30),
        eligible_departments="ECE",
        eligible_graduation_years="2028",
        min_cgpa=8.0,
        max_active_backlogs=0,
        required_skills="Python",
        status="approved",
    )
    db.session.add(opportunity)
    db.session.commit()

    return {
        "student_profile_id": student_profile.id,
        "company_id": company.id,
        "second_company_id": second_company.id,
        "opportunity_id": opportunity.id,
    }


def _login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def test_student_can_apply_and_duplicate_application_is_prevented(app, client):
    data = _create_recruitment_test_data()

    _login(client, "student@example.com", "StudentDemo123!")

    response = client.post(
        f"/student/opportunities/{data['opportunity_id']}/apply",
        data={
            "cover_letter": "I am interested in this opportunity.",
            "resume_source": "upload",
            "resume_file": (
                io.BytesIO(b"%PDF-1.4\n% Test resume"),
                "test_resume.pdf",
            ),
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    application = StudentApplication.query.filter_by(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
    ).first()

    assert application is not None
    assert application.status == "submitted"
    assert application.cover_letter == "I am interested in this opportunity."

    client.post(
        f"/student/opportunities/{data['opportunity_id']}/apply",
        data={"cover_letter": "Duplicate application"},
        follow_redirects=True,
    )

    assert StudentApplication.query.filter_by(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
    ).count() == 1


def test_ineligible_student_cannot_submit_application(app, client):
    data = _create_recruitment_test_data()

    opportunity = db.session.get(
        RecruitmentOpportunity, data["opportunity_id"]
    )
    opportunity.eligible_departments = "CSE"
    db.session.commit()

    _login(client, "student@example.com", "StudentDemo123!")

    response = client.post(
        f"/student/opportunities/{data['opportunity_id']}/apply",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert StudentApplication.query.count() == 0


def test_student_can_withdraw_own_submitted_application(app, client):
    data = _create_recruitment_test_data()

    application = StudentApplication(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
        status="submitted",
    )
    db.session.add(application)
    db.session.commit()
    application_id = application.id

    _login(client, "student@example.com", "StudentDemo123!")

    response = client.post(
        f"/student/applications/{application_id}/withdraw",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert db.session.get(StudentApplication, application_id).status == "withdrawn"


def test_recruiter_can_manage_application_status_workflow(app, client):
    data = _create_recruitment_test_data()

    application = StudentApplication(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
        status="submitted",
    )
    db.session.add(application)
    db.session.commit()
    application_id = application.id

    _login(client, "recruiter@example.com", "RecruiterDemo123!")

    response = client.get("/company/applicants")
    assert response.status_code == 200

    # Selection must not be allowed before shortlisting.
    client.post(
        f"/company/applications/{application_id}/status",
        data={"status": "selected"},
        follow_redirects=True,
    )
    assert db.session.get(StudentApplication, application_id).status == "submitted"

    for status in ("under_review", "shortlisted", "selected"):
        response = client.post(
            f"/company/applications/{application_id}/status",
            data={
                "status": status,
                "recruiter_notes": f"Updated to {status}",
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert db.session.get(
            StudentApplication, application_id
        ).status == status


def test_company_cannot_access_another_company_applicants(app, client):
    data = _create_recruitment_test_data()

    application = StudentApplication(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
        status="submitted",
    )
    db.session.add(application)
    db.session.commit()
    application_id = application.id

    _login(client, "another@example.com", "AnotherDemo123!")

    response = client.get("/company/applicants")
    assert response.status_code == 200
    assert b"Demo Student" not in response.data

    response = client.post(
        f"/company/applications/{application_id}/status",
        data={"status": "shortlisted"},
    )

    assert response.status_code == 404
    assert db.session.get(StudentApplication, application_id).status == "submitted"


# =========================================================
# GRADIENT: SKILL PASSPORT AND ASSESSMENT TESTS
# =========================================================

def _gradient_create_user(app, email, role="student", institution_id=None):
    """Create an isolated test user without changing existing fixtures."""
    with app.app_context():
        institution = Institution.query.filter_by(code="SRMIST").first()
        user = User(
            full_name=email.split("@")[0].title(),
            email=email,
            role=role,
            institution_id=institution_id or institution.id,
        )
        user.set_password("StudentDemo123!")
        db.session.add(user)
        db.session.flush()

        profile = None
        if role == "student":
            profile = StudentProfile(user_id=user.id)
            db.session.add(profile)

        db.session.commit()
        return user.id, profile.id if profile else None


def _gradient_login(client, email):
    return client.post(
        "/login",
        data={
            "email": email,
            "password": "StudentDemo123!",
        },
        follow_redirects=True,
    )


def test_skill_passport_page_loads_for_student(client, app):
    create_test_student_profile(app)
    _gradient_login(client, "student@example.com")

    response = client.get("/student/skills")

    assert response.status_code == 200
    assert b"Skill Passport" in response.data


def test_student_can_add_skill_with_https_evidence(client, app):
    from app.models import StudentSkill

    profile_id = create_test_student_profile(app)
    _gradient_login(client, "student@example.com")

    response = client.post(
        "/student/skills",
        data={
            "skill_name": "Verilog",
            "category": "hardware",
            "proficiency": "advanced",
            "years_experience": "1.5",
            "evidence_type": "project",
            "evidence_url": "https://github.com/example/verilog-project",
            "description": "RTL design and simulation experience.",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        skill = StudentSkill.query.filter_by(
            student_profile_id=profile_id,
            skill_name="Verilog",
        ).first()

        assert skill is not None
        assert skill.verification_status == "pending"
        assert skill.evidence_url.startswith("https://")
        assert skill.proficiency == "advanced"


def test_student_cannot_add_skill_with_http_evidence(client, app):
    from app.models import StudentSkill

    profile_id = create_test_student_profile(app)
    _gradient_login(client, "student@example.com")

    response = client.post(
        "/student/skills",
        data={
            "skill_name": "Python",
            "category": "software",
            "proficiency": "intermediate",
            "years_experience": "1",
            "evidence_type": "project",
            "evidence_url": "http://example.com/project",
            "description": "Test evidence validation.",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        assert StudentSkill.query.filter_by(
            student_profile_id=profile_id,
            skill_name="Python",
        ).count() == 0


def test_student_cannot_delete_another_students_skill(client, app):
    from app.models import StudentSkill

    create_test_student_profile(app)
    _, other_profile_id = _gradient_create_user(
        app, "another_student@example.com"
    )

    with app.app_context():
        skill = StudentSkill(
            student_profile_id=other_profile_id,
            skill_name="Embedded C",
            category="hardware",
            proficiency="intermediate",
            years_experience=1,
            evidence_type="project",
            verification_status="pending",
        )
        db.session.add(skill)
        db.session.commit()
        skill_id = skill.id

    _gradient_login(client, "student@example.com")

    response = client.post(
        f"/student/skills/{skill_id}/delete",
        follow_redirects=False,
    )

    assert response.status_code == 404

    with app.app_context():
        assert db.session.get(StudentSkill, skill_id) is not None


def test_admin_can_verify_student_skill(client, app):
    from app.models import StudentSkill

    profile_id = create_test_student_profile(app)
    _gradient_create_user(app, "admin@example.com", role="admin")

    with app.app_context():
        skill = StudentSkill(
            student_profile_id=profile_id,
            skill_name="Digital Electronics",
            category="hardware",
            proficiency="advanced",
            years_experience=2,
            evidence_type="certificate",
            evidence_url="https://example.com/certificate",
            verification_status="pending",
        )
        db.session.add(skill)
        db.session.commit()
        skill_id = skill.id

    _gradient_login(client, "admin@example.com")

    response = client.post(
        f"/admin/skills/{skill_id}/review",
        data={
            "decision": "verified",
            "verification_note": "Evidence reviewed successfully.",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        skill = db.session.get(StudentSkill, skill_id)
        assert skill.verification_status == "verified"
        assert skill.verified_by_user_id is not None
        assert skill.verified_at is not None


def test_admin_cannot_review_skill_from_another_institution(client, app):
    from app.models import StudentSkill

    institution_id = None

    with app.app_context():
        other_institution = Institution(
            name="Other Test Institution",
            code="OTHERTEST",
        )
        db.session.add(other_institution)
        db.session.commit()
        institution_id = other_institution.id

    _, other_profile_id = _gradient_create_user(
        app,
        "other_institution_student@example.com",
        institution_id=institution_id,
    )
    _gradient_create_user(app, "admin@example.com", role="admin")

    with app.app_context():
        skill = StudentSkill(
            student_profile_id=other_profile_id,
            skill_name="VLSI Design",
            category="hardware",
            proficiency="advanced",
            years_experience=1,
            evidence_type="project",
            verification_status="pending",
        )
        db.session.add(skill)
        db.session.commit()
        skill_id = skill.id

    _gradient_login(client, "admin@example.com")

    response = client.post(
        f"/admin/skills/{skill_id}/review",
        data={
            "decision": "verified",
            "verification_note": "Should not be permitted.",
        },
        follow_redirects=False,
    )

    assert response.status_code == 404

    with app.app_context():
        skill = db.session.get(StudentSkill, skill_id)
        assert skill.verification_status == "pending"
        assert skill.verified_by_user_id is None


def test_student_assessment_page_loads(client, app):
    create_test_student_profile(app)
    _gradient_login(client, "student@example.com")

    response = client.get("/student/assessments")

    assert response.status_code == 200


def test_admin_assessment_page_loads(client, app):
    _gradient_create_user(app, "admin@example.com", role="admin")
    _gradient_login(client, "admin@example.com")

    response = client.get("/admin/assessments")

    assert response.status_code == 200


def test_assessment_models_can_store_complete_attempt(app):
    import json
    from datetime import datetime, timedelta
    from uuid import uuid4
    from app.models import (
        TechnicalAssessment,
        AssessmentQuestion,
        AssessmentAttempt,
        AssessmentAnswer,
    )

    profile_id = create_test_student_profile(app)
    admin_id, _ = _gradient_create_user(
        app, "assessment_admin@example.com", role="admin"
    )

    with app.app_context():
        student_profile = db.session.get(StudentProfile, profile_id)
        institution_id = student_profile.user.institution_id

        assessment = TechnicalAssessment(
            institution_id=institution_id,
            created_by_user_id=admin_id,
            title="Python Fundamentals",
            description="A test assessment.",
            category="Programming",
            difficulty="beginner",
            duration_minutes=30,
            pass_percentage=50,
            max_attempts=2,
            status="published",
        )
        db.session.add(assessment)
        db.session.flush()

        question = AssessmentQuestion(
            assessment_id=assessment.id,
            question_text="What is the output of 2 + 2?",
            question_type="mcq",
            options_json=json.dumps(["3", "4", "5"]),
            correct_answer="4",
            marks=2,
            position=1,
        )
        db.session.add(question)
        db.session.flush()

        attempt = AssessmentAttempt(
            assessment_id=assessment.id,
            student_profile_id=profile_id,
            attempt_number=1,
            question_order_json=json.dumps([question.id]),
            deadline_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=30),
            total_marks=2,
            verification_code=str(uuid4()),
        )
        db.session.add(attempt)
        db.session.flush()

        answer = AssessmentAnswer(
            attempt_id=attempt.id,
            question_id=question.id,
            answer_text="4",
            marks_awarded=2,
        )
        db.session.add(answer)
        db.session.commit()

        saved_attempt = db.session.get(AssessmentAttempt, attempt.id)
        assert saved_attempt is not None
        assert saved_attempt.answers[0].answer_text == "4"
        assert saved_attempt.answers[0].marks_awarded == 2

# GRADIENT RESUME SECURITY AND SNAPSHOT TESTS

# =========================================================
# GRADIENT RESUME SECURITY AND SNAPSHOT TESTS
# =========================================================

def _use_temporary_resume_storage(app, tmp_path):
    app.config["PRIVATE_UPLOAD_FOLDER"] = str(tmp_path)
    Path(tmp_path).mkdir(parents=True, exist_ok=True)


def test_invalid_resume_pdf_is_rejected(app, client, tmp_path):
    _use_temporary_resume_storage(app, tmp_path)
    data = _create_recruitment_test_data()

    _login(client, "student@example.com", "StudentDemo123!")

    response = client.post(
        "/student/resume",
        data={
            "resume_file": (
                io.BytesIO(b"This is not a PDF"),
                "invalid.pdf",
            )
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    profile = db.session.get(StudentProfile, data["student_profile_id"])
    assert profile.saved_resume_storage_name is None
    assert list(Path(tmp_path).iterdir()) == []


def test_resume_larger_than_five_mb_is_rejected(app, client, tmp_path):
    _use_temporary_resume_storage(app, tmp_path)
    data = _create_recruitment_test_data()

    _login(client, "student@example.com", "StudentDemo123!")

    oversized_pdf = b"%PDF-" + (
        b"x" * (5 * 1024 * 1024)
    )

    response = client.post(
        "/student/resume",
        data={
            "resume_file": (
                io.BytesIO(oversized_pdf),
                "oversized.pdf",
            )
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    profile = db.session.get(StudentProfile, data["student_profile_id"])
    assert profile.saved_resume_storage_name is None
    assert list(Path(tmp_path).iterdir()) == []


def test_application_resume_snapshot_survives_saved_resume_replacement(
    app, client, tmp_path
):
    _use_temporary_resume_storage(app, tmp_path)
    data = _create_recruitment_test_data()

    _login(client, "student@example.com", "StudentDemo123!")

    original_pdf = b"%PDF-1.4\nORIGINAL STUDENT RESUME"

    response = client.post(
        "/student/resume",
        data={
            "resume_file": (
                io.BytesIO(original_pdf),
                "original_resume.pdf",
            )
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    profile = db.session.get(StudentProfile, data["student_profile_id"])
    original_saved_name = profile.saved_resume_storage_name

    assert original_saved_name
    assert (Path(tmp_path) / original_saved_name).read_bytes() == original_pdf

    response = client.post(
        f"/student/opportunities/{data['opportunity_id']}/apply",
        data={
            "cover_letter": "I am interested in this opportunity.",
            "resume_source": "saved",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    application = StudentApplication.query.filter_by(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
    ).first()

    assert application is not None
    assert application.resume_storage_name
    assert application.resume_storage_name != original_saved_name
    assert application.resume_original_filename == "original_resume.pdf"

    snapshot_name = application.resume_storage_name
    snapshot_path = Path(tmp_path) / snapshot_name

    assert snapshot_path.is_file()
    assert snapshot_path.read_bytes() == original_pdf

    replacement_pdf = b"%PDF-1.4\nREPLACEMENT STUDENT RESUME"

    response = client.post(
        "/student/resume",
        data={
            "resume_file": (
                io.BytesIO(replacement_pdf),
                "replacement_resume.pdf",
            )
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    profile = db.session.get(StudentProfile, data["student_profile_id"])

    assert profile.saved_resume_storage_name != original_saved_name
    assert profile.saved_resume_original_filename == "replacement_resume.pdf"

    # Replacing the profile resume must not delete or modify the application copy.
    assert not (Path(tmp_path) / original_saved_name).exists()
    assert snapshot_path.is_file()
    assert snapshot_path.read_bytes() == original_pdf

    # Switch from the student session to the owning recruiter account.
    client.get("/logout", follow_redirects=True)
    _login(client, "recruiter@example.com", "RecruiterDemo123!")

    response = client.get(
        f"/company/applications/{application.id}/resume"
    )

    assert response.status_code == 200, (
        f"Resume download returned {response.status_code}: "
        f"{response.get_data(as_text=True)[:2000]}"
    )
    assert response.mimetype == "application/pdf"
    assert response.data == original_pdf
    assert "original_resume.pdf" in response.headers.get(
        "Content-Disposition", ""
    )


def test_another_company_cannot_download_application_resume(
    app, client, tmp_path
):
    _use_temporary_resume_storage(app, tmp_path)
    data = _create_recruitment_test_data()

    resume_name = "private-test-resume.pdf"
    resume_content = b"%PDF-1.4\nPRIVATE APPLICATION RESUME"

    (Path(tmp_path) / resume_name).write_bytes(resume_content)

    application = StudentApplication(
        student_profile_id=data["student_profile_id"],
        opportunity_id=data["opportunity_id"],
        cover_letter="Application cover letter.",
        resume_storage_name=resume_name,
        resume_original_filename="private_resume.pdf",
        resume_size_bytes=len(resume_content),
        status="submitted",
    )
    db.session.add(application)
    db.session.commit()

    _login(client, "another@example.com", "AnotherDemo123!")

    response = client.get(
        f"/company/applications/{application.id}/resume"
    )

    assert response.status_code == 404
    assert response.data != resume_content


def test_unauthenticated_user_cannot_download_application_resume(
    app, client, tmp_path
):
    _use_temporary_resume_storage(app, tmp_path)

    response = client.get("/company/applications/1/resume")

    assert response.status_code == 302
    assert "/login" in response.headers.get("Location", "")


def test_unauthenticated_user_cannot_download_saved_resume(
    app, client, tmp_path
):
    _use_temporary_resume_storage(app, tmp_path)

    response = client.get("/student/resume/download")

    assert response.status_code == 302
    assert "/login" in response.headers.get("Location", "")

