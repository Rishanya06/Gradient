from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user, login_required

from app.extensions import db
from app.models import (
    CompanyProfile,
    Institution,
    StudentProfile,
    User,
)

auth_bp = Blueprint("auth", __name__)


@auth_bp.before_app_request
def gradient_demo_safety_guard():
    """Keep public demonstration accounts read-only."""
    if (
        current_app.config.get("DEMO_MODE")
        and request.path.startswith("/register")
    ):
        abort(404)

    if not current_app.config.get("DEMO_MODE"):
        return None

    if (
        current_user.is_authenticated
        and current_user.email
        in current_app.config.get("DEMO_ACCOUNT_EMAILS", {}).values()
        and request.method in {"POST", "PUT", "PATCH", "DELETE"}
    ):
        abort(403)

    return None


@auth_bp.route("/demo/<role>", methods=["POST"])
def demo_login(role):
    """Sign into one of the pre-provisioned read-only demo accounts."""
    if not current_app.config.get("DEMO_MODE"):
        abort(404)

    if role not in {"student", "company", "admin"}:
        abort(404)

    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard"))

    email = current_app.config["DEMO_ACCOUNT_EMAILS"][role]
    user = db.session.execute(
        select(User).filter_by(email=email, role=role)
    ).scalar_one_or_none()

    if not user or not user.is_active:
        flash(
            "The demonstration account is not ready yet. Please try again shortly.",
            "warning",
        )
        return redirect(url_for("auth.login"))

    if role == "company":
        profile = user.company_profile
        if not profile or profile.verification_status != "verified":
            flash("The company demonstration account is not ready.", "warning")
            return redirect(url_for("auth.login"))

    login_user(user)
    flash(
        f"You are exploring the GRADIENT {role} demonstration portal. "
        "Demo accounts are read-only.",
        "info",
    )
    return redirect(url_for("auth.dashboard"))



def get_default_institution():
    return db.session.execute(
        select(Institution).filter_by(code="SRMIST")
    ).scalar_one_or_none()


def registration_error(message, template, **context):
    flash(message, "danger")
    return render_template(template, **context)


@auth_bp.route("/", methods=["GET"])
def home():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/register", methods=["GET"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard"))
    return render_template("auth/register.html")


@auth_bp.route("/register/student", methods=["GET", "POST"])
def register_student():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard"))

    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        register_number = request.form.get("register_number", "").strip()
        department = request.form.get("department", "").strip()
        programme = request.form.get("programme", "").strip()
        academic_year = request.form.get("academic_year", "").strip()

        try:
            graduation_year = int(request.form.get("graduation_year", ""))
            cgpa = float(request.form.get("cgpa", ""))
            backlogs = int(request.form.get("active_backlogs", "0"))
        except (TypeError, ValueError):
            return registration_error(
                "Enter valid graduation year, CGPA and backlog values.",
                "auth/register_student.html",
            )

        if not all([
            name, email, password, register_number,
            department, programme, academic_year
        ]):
            return registration_error(
                "Please complete all required fields.",
                "auth/register_student.html",
            )

        if "@" not in email or len(email) > 255:
            return registration_error(
                "Enter a valid email address.",
                "auth/register_student.html",
            )

        if len(password) < 8:
            return registration_error(
                "Password must contain at least 8 characters.",
                "auth/register_student.html",
            )

        if password != confirm_password:
            return registration_error(
                "The passwords do not match.",
                "auth/register_student.html",
            )

        if not 0 <= cgpa <= 10 or backlogs < 0 or graduation_year < 2020:
            return registration_error(
                "Check your CGPA, backlog count and graduation year.",
                "auth/register_student.html",
            )

        if db.session.execute(
            select(User).filter_by(email=email)
        ).scalar_one_or_none():
            return registration_error(
                "An account with this email already exists.",
                "auth/register_student.html",
            )

        if db.session.execute(
            select(StudentProfile).filter_by(
                register_number=register_number
            )
        ).scalar_one_or_none():
            return registration_error(
                "This register number is already registered.",
                "auth/register_student.html",
            )

        institution = get_default_institution()
        if institution is None:
            return registration_error(
                "The institution has not been initialized. Contact the administrator.",
                "auth/register_student.html",
            )

        user = User(
            full_name=name,
            email=email,
            role="student",
            account_status="active",
            institution_id=institution.id,
        )
        user.set_password(password)

        try:
            db.session.add(user)
            db.session.flush()

            profile = StudentProfile(
                user_id=user.id,
                register_number=register_number,
                department=department,
                programme=programme,
                academic_year=academic_year,
                graduation_year=graduation_year,
                cgpa=cgpa,
                active_backlogs=backlogs,
                profile_completion=50,
            )
            db.session.add(profile)
            db.session.commit()

        except IntegrityError:
            db.session.rollback()
            return registration_error(
                "This email or register number is already in use.",
                "auth/register_student.html",
            )

        login_user(user)
        flash("Your student account has been created successfully.", "success")
        return redirect(url_for("auth.dashboard"))

    return render_template("auth/register_student.html")


@auth_bp.route("/register/company", methods=["GET", "POST"])
def register_company():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard"))

    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        company_name = request.form.get("company_name", "").strip()
        website = request.form.get("website", "").strip()
        industry = request.form.get("industry", "").strip()
        description = request.form.get("description", "").strip()

        if not all([name, email, password, company_name, industry]):
            return registration_error(
                "Complete all required fields.",
                "auth/register_company.html",
            )

        if "@" not in email or len(email) > 255:
            return registration_error(
                "Enter a valid email address.",
                "auth/register_company.html",
            )

        if len(password) < 8:
            return registration_error(
                "Password must contain at least 8 characters.",
                "auth/register_company.html",
            )

        if password != confirm_password:
            return registration_error(
                "The passwords do not match.",
                "auth/register_company.html",
            )

        if db.session.execute(
            select(User).filter_by(email=email)
        ).scalar_one_or_none():
            return registration_error(
                "An account with this email already exists.",
                "auth/register_company.html",
            )

        institution = get_default_institution()

        user = User(
            full_name=name,
            email=email,
            role="company",
            account_status="active",
            institution_id=institution.id if institution else None,
        )
        user.set_password(password)

        try:
            db.session.add(user)
            db.session.flush()

            profile = CompanyProfile(
                user_id=user.id,
                company_name=company_name,
                website=website or None,
                industry=industry,
                description=description or None,
                verification_status="pending",
            )
            db.session.add(profile)
            db.session.commit()

        except IntegrityError:
            db.session.rollback()
            return registration_error(
                "This email is already registered.",
                "auth/register_company.html",
            )

        login_user(user)
        flash(
            "Your company account is registered and awaiting placement-cell verification.",
            "info",
        )
        return redirect(url_for("auth.dashboard"))

    return render_template("auth/register_company.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = db.session.execute(
            select(User).filter_by(email=email)
        ).scalar_one_or_none()

        if user and user.check_password(password) and user.is_active:
            login_user(user)
            flash("Welcome back to GRADIENT.", "success")
            return redirect(url_for("auth.dashboard"))

        flash("Invalid email or password, or account inactive.", "danger")

    return render_template("auth/login.html")

@auth_bp.route("/dashboard")
@login_required
def dashboard():
    if current_user.role == "student":
        return redirect(url_for("student.dashboard"))

    if current_user.role == "company":
        profile = current_user.company_profile

        if not profile or profile.verification_status != "verified":
            return redirect(url_for("auth.company_pending"))

        return redirect(url_for("company.dashboard"))

    if current_user.role == "admin":
        return redirect(url_for("admin.dashboard"))

    logout_user()
    flash("Your account has an unsupported role.", "danger")
    return redirect(url_for("auth.login"))


@auth_bp.route("/company/pending")
@login_required
def company_pending():
    if current_user.role != "company":
        flash("Access denied.", "danger")
        return redirect(url_for("auth.dashboard"))

    profile = current_user.company_profile
    status = profile.verification_status if profile else "incomplete"

    return render_template(
        "auth/company_pending.html",
        verification_status=status,
    )


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
