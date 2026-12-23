
from functools import wraps

from flask import (
    Blueprint, abort, flash, redirect, render_template,
    request, url_for, send_file
)
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.document_storage import (
    save_resume_upload,
    copy_resume_file,
    resolve_resume_path,
    delete_resume_file,
)
from app.models import (
    StudentProfile,
    StudentProfileDetails,
    CompanyProfile,
    RecruitmentOpportunity,
    StudentApplication,
    User,
)


student_bp = Blueprint("student", __name__, url_prefix="/student")


def student_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        if current_user.role != "student":
            abort(403)
        return view(*args, **kwargs)
    return wrapped_view


def calculate_profile_completion(profile, details):
    values = [
        current_user.full_name,
        current_user.email,
        profile.register_number,
        profile.department,
        profile.programme,
        profile.academic_year,
        profile.graduation_year,
        profile.cgpa,
        profile.active_backlogs,
        details.bio,
        details.technical_skills,
        details.soft_skills,
        details.interests,
        details.career_interests,
        details.preferred_work_mode,
        details.github_url,
        details.linkedin_url,
        details.portfolio_url,
    ]

    completed = sum(
        1 for value in values
        if value is not None and str(value).strip() != ""
    )
    return round((completed / len(values)) * 100)


@student_bp.route("/dashboard")
@student_required
def dashboard():
    profile = current_user.student_profile
    details = profile.details if profile else None

    return render_template(
        "student/dashboard.html",
        profile=profile,
        details=details,
        completion=profile.profile_completion if profile else 0,
    )


@student_bp.route("/profile", methods=["GET", "POST"])
@student_required
def profile():
    student_profile = current_user.student_profile

    if student_profile is None:
        flash(
            "Your academic profile has not been created. Please contact the administrator.",
            "warning",
        )
        return redirect(url_for("student.dashboard"))

    details = student_profile.details

    if details is None:
        details = StudentProfileDetails(student_profile=student_profile)
        db.session.add(details)
        db.session.flush()

    if request.method == "POST":
        fields = {
            "bio": 1500,
            "technical_skills": 1000,
            "soft_skills": 1000,
            "interests": 1000,
            "career_interests": 1000,
            "github_url": 255,
            "linkedin_url": 255,
            "portfolio_url": 255,
        }

        for field, max_length in fields.items():
            value = request.form.get(field, "").strip()
            if len(value) > max_length:
                flash(f"{field.replace('_', ' ').title()} is too long.", "danger")
                return render_template(
                    "student/profile.html",
                    profile=student_profile,
                    details=details,
                )
            setattr(details, field, value or None)

        work_mode = request.form.get("preferred_work_mode", "Any")
        if work_mode not in {"Any", "On-site", "Hybrid", "Remote"}:
            flash("Please select a valid work preference.", "danger")
            return render_template(
                "student/profile.html",
                profile=student_profile,
                details=details,
            )

        details.preferred_work_mode = work_mode

        for field in ("github_url", "linkedin_url", "portfolio_url"):
            value = getattr(details, field)
            if value and not value.startswith(("https://", "http://")):
                flash("Profile links must begin with https:// or http://.", "danger")
                return render_template(
                    "student/profile.html",
                    profile=student_profile,
                    details=details,
                )

        student_profile.profile_completion = calculate_profile_completion(
            student_profile, details
        )

        try:
            db.session.commit()
            flash("Your profile has been updated successfully.", "success")
            return redirect(url_for("student.profile"))
        except Exception:
            db.session.rollback()
            flash("We couldn't save your profile. Please try again.", "danger")

    return render_template(
        "student/profile.html",
        profile=student_profile,
        details=details,
    )


# ---------------------------------------------------------------------
# Student portfolio: projects and experience
# ---------------------------------------------------------------------

from datetime import date, timezone
from app.models import StudentProject, StudentExperience


def _student_profile_or_redirect():
    profile = current_user.student_profile
    if profile is None:
        flash("Your academic profile is not available.", "warning")
        return None
    return profile


def _parse_portfolio_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("Please enter valid dates.")


def _valid_optional_url(value):
    return not value or (
        value.startswith("https://")
        and len(value) <= 255
    )


@student_bp.route("/projects")
@student_required
def projects():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    items = StudentProject.query.filter_by(
        student_profile_id=profile.id
    ).order_by(StudentProject.created_at.desc()).all()

    return render_template("student/projects.html", projects=items)


@student_bp.route("/projects/new", methods=["GET", "POST"])
@student_required
def project_new():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        technologies = request.form.get("technologies", "").strip()
        project_url = request.form.get("project_url", "").strip()

        try:
            start_date = _parse_portfolio_date(request.form.get("start_date"))
            end_date = _parse_portfolio_date(request.form.get("end_date"))

            if not title or len(title) > 180:
                raise ValueError("Project title is required and must be under 180 characters.")
            if len(description) > 5000 or len(technologies) > 500:
                raise ValueError("Description or technologies exceed the allowed length.")
            if not _valid_optional_url(project_url):
                raise ValueError("Project links must use HTTPS.")
            if start_date and end_date and end_date < start_date:
                raise ValueError("Project end date cannot be before its start date.")

            item = StudentProject(
                student_profile_id=profile.id,
                title=title,
                description=description or None,
                technologies=technologies or None,
                project_url=project_url or None,
                start_date=start_date,
                end_date=end_date,
            )
            db.session.add(item)
            db.session.commit()
            flash("Project added to your portfolio.", "success")
            return redirect(url_for("student.projects"))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
        except Exception:
            db.session.rollback()
            flash("Unable to save the project. Please try again.", "danger")

    return render_template("student/project_form.html", project=None)


@student_bp.route("/projects/<int:project_id>/edit", methods=["GET", "POST"])
@student_required
def project_edit(project_id):
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    item = StudentProject.query.filter_by(
        id=project_id,
        student_profile_id=profile.id,
    ).first_or_404()

    if request.method == "POST":
        try:
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            technologies = request.form.get("technologies", "").strip()
            project_url = request.form.get("project_url", "").strip()
            start_date = _parse_portfolio_date(request.form.get("start_date"))
            end_date = _parse_portfolio_date(request.form.get("end_date"))

            if not title or len(title) > 180:
                raise ValueError("Project title is required and must be under 180 characters.")
            if len(description) > 5000 or len(technologies) > 500:
                raise ValueError("Description or technologies exceed the allowed length.")
            if not _valid_optional_url(project_url):
                raise ValueError("Project links must use HTTPS.")
            if start_date and end_date and end_date < start_date:
                raise ValueError("Project end date cannot be before its start date.")

            item.title = title
            item.description = description or None
            item.technologies = technologies or None
            item.project_url = project_url or None
            item.start_date = start_date
            item.end_date = end_date

            db.session.commit()
            flash("Project updated successfully.", "success")
            return redirect(url_for("student.projects"))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
        except Exception:
            db.session.rollback()
            flash("Unable to update the project. Please try again.", "danger")

    return render_template("student/project_form.html", project=item)


@student_bp.route("/projects/<int:project_id>/delete", methods=["POST"])
@student_required
def project_delete(project_id):
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    item = StudentProject.query.filter_by(
        id=project_id,
        student_profile_id=profile.id,
    ).first_or_404()

    db.session.delete(item)
    db.session.commit()
    flash("Project removed from your portfolio.", "success")
    return redirect(url_for("student.projects"))


@student_bp.route("/experience")
@student_required
def experience():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    items = StudentExperience.query.filter_by(
        student_profile_id=profile.id
    ).order_by(StudentExperience.start_date.desc()).all()

    return render_template("student/experience.html", experiences=items)


@student_bp.route("/experience/new", methods=["GET", "POST"])
@student_required
def experience_new():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    if request.method == "POST":
        try:
            role = request.form.get("role", "").strip()
            organization = request.form.get("organization", "").strip()
            description = request.form.get("description", "").strip()
            employment_type = request.form.get("employment_type", "").strip()
            currently_working = request.form.get("currently_working") == "on"
            start_date = _parse_portfolio_date(request.form.get("start_date"))
            end_date = None if currently_working else _parse_portfolio_date(
                request.form.get("end_date")
            )

            if not role or len(role) > 180:
                raise ValueError("Role is required and must be under 180 characters.")
            if not organization or len(organization) > 180:
                raise ValueError("Organization is required and must be under 180 characters.")
            if len(description) > 5000:
                raise ValueError("Description must be under 5000 characters.")
            if employment_type and employment_type not in {
                "Internship", "Full-time", "Part-time", "Contract", "Volunteer", "Other"
            }:
                raise ValueError("Select a valid experience type.")
            if start_date and end_date and end_date < start_date:
                raise ValueError("End date cannot be before start date.")

            item = StudentExperience(
                student_profile_id=profile.id,
                role=role,
                organization=organization,
                description=description or None,
                employment_type=employment_type or None,
                start_date=start_date,
                end_date=end_date,
                currently_working=currently_working,
            )
            db.session.add(item)
            db.session.commit()
            flash("Experience added to your portfolio.", "success")
            return redirect(url_for("student.experience"))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
        except Exception:
            db.session.rollback()
            flash("Unable to save the experience. Please try again.", "danger")

    return render_template("student/experience_form.html", experience=None)


@student_bp.route("/experience/<int:experience_id>/edit", methods=["GET", "POST"])
@student_required
def experience_edit(experience_id):
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    item = StudentExperience.query.filter_by(
        id=experience_id,
        student_profile_id=profile.id,
    ).first_or_404()

    if request.method == "POST":
        try:
            role = request.form.get("role", "").strip()
            organization = request.form.get("organization", "").strip()
            description = request.form.get("description", "").strip()
            employment_type = request.form.get("employment_type", "").strip()
            currently_working = request.form.get("currently_working") == "on"
            start_date = _parse_portfolio_date(request.form.get("start_date"))
            end_date = None if currently_working else _parse_portfolio_date(
                request.form.get("end_date")
            )

            if not role or len(role) > 180:
                raise ValueError("Role is required and must be under 180 characters.")
            if not organization or len(organization) > 180:
                raise ValueError("Organization is required and must be under 180 characters.")
            if len(description) > 5000:
                raise ValueError("Description must be under 5000 characters.")
            if employment_type and employment_type not in {
                "Internship", "Full-time", "Part-time", "Contract", "Volunteer", "Other"
            }:
                raise ValueError("Select a valid experience type.")
            if start_date and end_date and end_date < start_date:
                raise ValueError("End date cannot be before start date.")

            item.role = role
            item.organization = organization
            item.description = description or None
            item.employment_type = employment_type or None
            item.start_date = start_date
            item.end_date = end_date
            item.currently_working = currently_working

            db.session.commit()
            flash("Experience updated successfully.", "success")
            return redirect(url_for("student.experience"))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
        except Exception:
            db.session.rollback()
            flash("Unable to update the experience. Please try again.", "danger")

    return render_template("student/experience_form.html", experience=item)


@student_bp.route("/experience/<int:experience_id>/delete", methods=["POST"])
@student_required
def experience_delete(experience_id):
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    item = StudentExperience.query.filter_by(
        id=experience_id,
        student_profile_id=profile.id,
    ).first_or_404()

    db.session.delete(item)
    db.session.commit()
    flash("Experience removed from your portfolio.", "success")
    return redirect(url_for("student.experience"))


# ---------------------------------------------------------------------
# Student opportunity discovery and mandatory eligibility
# ---------------------------------------------------------------------

def _criteria_list(value):
    """Convert comma-separated criteria into normalized values."""
    if not value:
        return []
    return [
        item.strip().casefold()
        for item in value.split(",")
        if item.strip()
    ]


def _normalize_department(value):
    """Map common department abbreviations and names to canonical names."""
    import re

    if not value:
        return ""

    key = re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()
    key = " ".join(key.split())

    aliases = {
        # Electronics and Communication Engineering
        "ece": "electronics and communication engineering",
        "electronics and communication": "electronics and communication engineering",
        "electronics communication": "electronics and communication engineering",
        "electronics communication engineering": "electronics and communication engineering",
        "electronics and communication engineering": "electronics and communication engineering",
        "electronics and communications engineering": "electronics and communication engineering",

        # Computer Science and Engineering
        "cse": "computer science and engineering",
        "computer science": "computer science and engineering",
        "computer science engineering": "computer science and engineering",
        "computer science and engineering": "computer science and engineering",

        # Electrical and Electronics Engineering
        "eee": "electrical and electronics engineering",
        "electrical and electronics": "electrical and electronics engineering",
        "electrical electronics engineering": "electrical and electronics engineering",
        "electrical and electronics engineering": "electrical and electronics engineering",

        # Information Technology
        "it": "information technology",
        "information technology": "information technology",

        # Mechanical Engineering
        "mech": "mechanical engineering",
        "mechanical": "mechanical engineering",
        "mechanical engineering": "mechanical engineering",

        # Civil Engineering
        "civil": "civil engineering",
        "civil engineering": "civil engineering",
    }

    return aliases.get(key, key)


def evaluate_opportunity_eligibility(profile, opportunity):
    """
    Evaluate mandatory academic criteria independently from skill matching.
    A skill match can never override a failed mandatory requirement.
    """
    checks = []

    departments = _criteria_list(opportunity.eligible_departments)
    if departments:
        student_department = _normalize_department(profile.department)
        accepted_departments = {
            _normalize_department(department)
            for department in departments
        }
        passed = bool(student_department) and student_department in accepted_departments
        checks.append({
            "name": "Department",
            "passed": passed,
            "detail": (
                f"Your department: {profile.department or 'Not provided'}. "
                f"Accepted: {', '.join(opportunity.eligible_departments.split(','))}."
            ),
        })

    years = _criteria_list(opportunity.eligible_graduation_years)
    if years:
        student_year = (
            str(profile.graduation_year)
            if profile.graduation_year is not None
            else ""
        )
        passed = student_year in years
        checks.append({
            "name": "Graduation year",
            "passed": passed,
            "detail": (
                f"Your graduation year: {student_year or 'Not provided'}. "
                f"Accepted: {opportunity.eligible_graduation_years}."
            ),
        })

    minimum_cgpa = opportunity.min_cgpa or 0
    if minimum_cgpa > 0:
        passed = (
            profile.cgpa is not None
            and profile.cgpa >= minimum_cgpa
        )
        checks.append({
            "name": "Minimum CGPA",
            "passed": passed,
            "detail": (
                f"Required: {minimum_cgpa:.2f}; "
                f"your CGPA: {profile.cgpa if profile.cgpa is not None else 'Not provided'}."
            ),
        })

    maximum_backlogs = opportunity.max_active_backlogs
    if maximum_backlogs is not None:
        passed = (
            profile.active_backlogs is not None
            and profile.active_backlogs <= maximum_backlogs
        )
        checks.append({
            "name": "Active backlogs",
            "passed": passed,
            "detail": (
                f"Maximum allowed: {maximum_backlogs}; "
                f"your active backlogs: "
                f"{profile.active_backlogs if profile.active_backlogs is not None else 'Not provided'}."
            ),
        })

    eligible = all(check["passed"] for check in checks)

    return {
        "eligible": eligible,
        "checks": checks,
        "failed_count": sum(not check["passed"] for check in checks),
    }


def calculate_skill_match(profile, opportunity):
    """Return a transparent skill overlap score, not an eligibility decision."""
    details = profile.details
    student_skills = set(
        _criteria_list(details.technical_skills if details else "")
    )
    required_skills = _criteria_list(opportunity.required_skills)
    preferred_skills = _criteria_list(opportunity.preferred_skills)

    matched_required = [
        skill for skill in required_skills if skill in student_skills
    ]
    matched_preferred = [
        skill for skill in preferred_skills if skill in student_skills
    ]

    total = len(required_skills) + len(preferred_skills)
    matched = len(matched_required) + len(matched_preferred)
    score = round((matched / total) * 100) if total else None

    return {
        "score": score,
        "matched_required": matched_required,
        "missing_required": [
            skill for skill in required_skills
            if skill not in student_skills
        ],
        "matched_preferred": matched_preferred,
        "total": total,
    }


def _visible_opportunities_query():
    """Only show approved opportunities from verified companies at this institution."""
    return (
        RecruitmentOpportunity.query
        .join(
            CompanyProfile,
            RecruitmentOpportunity.company_profile_id == CompanyProfile.id,
        )
        .join(User, CompanyProfile.user_id == User.id)
        .filter(
            RecruitmentOpportunity.status == "approved",
            RecruitmentOpportunity.application_deadline >= date.today(),
            CompanyProfile.verification_status == "verified",
            User.institution_id == current_user.institution_id,
        )
    )


@student_bp.route("/opportunities")
@student_required
def opportunities():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    search = request.args.get("q", "").strip()[:100]
    role_type = request.args.get("role_type", "").strip()
    work_mode = request.args.get("work_mode", "").strip()

    allowed_roles = {
        "internship", "full_time", "graduate",
        "part_time", "contract",
    }
    allowed_modes = {"onsite", "hybrid", "remote"}

    query = _visible_opportunities_query()

    if search:
        query = query.filter(
            or_(
                RecruitmentOpportunity.title.ilike(f"%{search}%"),
                RecruitmentOpportunity.description.ilike(f"%{search}%"),
                RecruitmentOpportunity.required_skills.ilike(f"%{search}%"),
                RecruitmentOpportunity.preferred_skills.ilike(f"%{search}%"),
                CompanyProfile.company_name.ilike(f"%{search}%"),
            )
        )

    if role_type in allowed_roles:
        query = query.filter(RecruitmentOpportunity.role_type == role_type)
    else:
        role_type = ""

    if work_mode in allowed_modes:
        query = query.filter(RecruitmentOpportunity.work_mode == work_mode)
    else:
        work_mode = ""

    records = query.order_by(
        RecruitmentOpportunity.application_deadline.asc(),
        RecruitmentOpportunity.created_at.desc(),
    ).all()

    opportunity_results = []
    for item in records:
        opportunity_results.append({
            "item": item,
            "eligibility": evaluate_opportunity_eligibility(profile, item),
            "skills": calculate_skill_match(profile, item),
        })

    return render_template(
        "student/opportunities.html",
        opportunity_results=opportunity_results,
        search=search,
        selected_role=role_type,
        selected_mode=work_mode,
    )



@student_bp.route("/resume", methods=["GET", "POST"])
@student_required
def manage_resume():
    profile = _student_profile_or_redirect()

    if profile is None:
        return redirect(url_for("student.dashboard"))

    if request.method == "POST":
        upload = request.files.get("resume_file")

        try:
            storage_name, original_name, size = save_resume_upload(upload)
        except ValueError as error:
            flash(str(error), "danger")
            return redirect(url_for("student.manage_resume"))

        old_storage_name = profile.saved_resume_storage_name

        profile.saved_resume_storage_name = storage_name
        profile.saved_resume_original_filename = original_name
        profile.saved_resume_size_bytes = size

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            delete_resume_file(storage_name)
            raise

        if old_storage_name:
            delete_resume_file(old_storage_name)

        flash("Your saved resume has been updated successfully.", "success")
        return redirect(url_for("student.manage_resume"))

    return render_template(
        "student/resume.html",
        profile=profile,
    )


@student_bp.get("/resume/download")
@student_required
def download_saved_resume():
    profile = _student_profile_or_redirect()

    if profile is None or not profile.saved_resume_storage_name:
        abort(404)

    try:
        path = resolve_resume_path(profile.saved_resume_storage_name)
    except (ValueError, FileNotFoundError):
        abort(404)

    return send_file(
        path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=profile.saved_resume_original_filename or "resume.pdf",
    )

@student_bp.route("/opportunities/<int:opportunity_id>")
@student_required
def opportunity_detail(opportunity_id):
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    item = _visible_opportunities_query().filter(
        RecruitmentOpportunity.id == opportunity_id
    ).first_or_404()

    eligibility = evaluate_opportunity_eligibility(profile, item)
    skills = calculate_skill_match(profile, item)

    return render_template(
        "student/opportunity_detail.html",
        opportunity=item,
        eligibility=eligibility,
        skills=skills,
    )


# Student application workflow

@student_bp.route("/opportunities/<int:opportunity_id>/apply", methods=["POST"])
@student_required

def apply_to_opportunity(opportunity_id):
    profile = _student_profile_or_redirect()

    if profile is None:
        return redirect(url_for("student.dashboard"))

    opportunity = (
        _visible_opportunities_query()
        .filter(RecruitmentOpportunity.id == opportunity_id)
        .first_or_404()
    )

    eligibility = evaluate_opportunity_eligibility(profile, opportunity)

    if not eligibility["eligible"]:
        flash(
            "You do not meet all mandatory eligibility criteria for this opportunity.",
            "danger",
        )
        return redirect(
            url_for("student.opportunity_detail", opportunity_id=opportunity.id)
        )

    existing = StudentApplication.query.filter_by(
        student_profile_id=profile.id,
        opportunity_id=opportunity.id,
    ).first()

    if existing:
        flash("You have already applied to this opportunity.", "warning")
        return redirect(url_for("student.applications"))

    cover_letter = request.form.get("cover_letter", "").strip()

    if not cover_letter:
        flash("A cover letter is required for this application.", "danger")
        return redirect(
            url_for("student.opportunity_detail", opportunity_id=opportunity.id)
        )

    if len(cover_letter) > 5000:
        flash("Cover letter must not exceed 5,000 characters.", "danger")
        return redirect(
            url_for("student.opportunity_detail", opportunity_id=opportunity.id)
        )

    resume_source = request.form.get("resume_source", "upload")
    new_application_resume = None

    try:
        if resume_source == "saved":
            if not profile.saved_resume_storage_name:
                raise ValueError(
                    "You do not have a saved resume. Upload a PDF instead."
                )

            # Copy the saved file so this application has its own snapshot.
            new_application_resume = copy_resume_file(
                profile.saved_resume_storage_name
            )
            original_name = profile.saved_resume_original_filename or "resume.pdf"
            resume_path = resolve_resume_path(new_application_resume)
            resume_size = resume_path.stat().st_size

        elif resume_source == "upload":
            (
                new_application_resume,
                original_name,
                resume_size,
            ) = save_resume_upload(request.files.get("resume_file"))

        else:
            raise ValueError("Select a valid resume option.")

    except (ValueError, FileNotFoundError) as error:
        flash(str(error), "danger")
        return redirect(
            url_for("student.opportunity_detail", opportunity_id=opportunity.id)
        )

    application = StudentApplication(
        student_profile_id=profile.id,
        opportunity_id=opportunity.id,
        cover_letter=cover_letter,
        resume_storage_name=new_application_resume,
        resume_original_filename=original_name,
        resume_size_bytes=resume_size,
        status="submitted",
    )

    db.session.add(application)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        delete_resume_file(new_application_resume)
        flash("You have already applied to this opportunity.", "warning")
        return redirect(url_for("student.applications"))
    except Exception:
        db.session.rollback()
        delete_resume_file(new_application_resume)
        raise

    flash("Your application and resume have been submitted successfully!", "success")
    return redirect(url_for("student.applications"))


@student_bp.route("/applications")
@student_required
def applications():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    records = (
        StudentApplication.query
        .filter_by(student_profile_id=profile.id)
        .order_by(StudentApplication.submitted_at.desc())
        .all()
    )

    return render_template(
        "student/applications.html",
        applications=records,
    )


@student_bp.route("/applications/<int:application_id>/withdraw", methods=["POST"])
@student_required
def withdraw_application(application_id):
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    application = StudentApplication.query.filter_by(
        id=application_id,
        student_profile_id=profile.id,
    ).first_or_404()

    if application.status != "submitted":
        flash(
            "Only applications that are still submitted can be withdrawn.",
            "warning",
        )
        return redirect(url_for("student.applications"))

    application.status = "withdrawn"
    db.session.commit()

    flash("Your application has been withdrawn.", "success")
    return redirect(url_for("student.applications"))


# ---------------------------------------------------------------------
# Student interviews, calendar and notifications
# ---------------------------------------------------------------------

from app.models import InterviewSchedule, Notification


@student_bp.route("/interviews")
@student_required
def interviews():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    records = (
        InterviewSchedule.query
        .join(StudentApplication)
        .filter(StudentApplication.student_profile_id == profile.id)
        .order_by(InterviewSchedule.scheduled_at.asc())
        .all()
    )

    return render_template("student/interviews.html", interviews=records)


@student_bp.route("/calendar")
@student_required
def calendar():
    profile = _student_profile_or_redirect()
    if profile is None:
        return redirect(url_for("student.dashboard"))

    records = (
        InterviewSchedule.query
        .join(StudentApplication)
        .filter(
            StudentApplication.student_profile_id == profile.id,
            InterviewSchedule.status == "scheduled",
        )
        .order_by(InterviewSchedule.scheduled_at.asc())
        .all()
    )

    return render_template("student/calendar.html", interviews=records)


@student_bp.route("/notifications")
@student_required
def notifications():
    records = (
        Notification.query
        .filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .all()
    )

    return render_template("student/notifications.html", notifications=records)


@student_bp.route(
    "/notifications/<int:notification_id>/read",
    methods=["POST"],
)
@student_required
def mark_notification_read(notification_id):
    notification = Notification.query.filter_by(
        id=notification_id,
        user_id=current_user.id,
    ).first_or_404()

    notification.is_read = True
    db.session.commit()

    return redirect(url_for("student.notifications"))


# ---------------------------------------------------------------------
# Student campus events and registrations
# ---------------------------------------------------------------------

from datetime import datetime
from app.models import (
    CampusEvent, EventRegistration, Achievement, StudentAchievement,
)


@student_bp.route("/events")
@student_required
def campus_events():
    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    records = (
        CampusEvent.query
        .filter_by(
            institution_id=current_user.institution_id,
            status="published",
        )
        .order_by(CampusEvent.starts_at.asc())
        .all()
    )

    registrations = {
        r.event_id: r
        for r in EventRegistration.query.filter_by(
            student_profile_id=profile.id
        ).all()
    }

    return render_template(
        "student/events.html",
        events=records,
        registrations=registrations,
    )


@student_bp.post("/events/<int:event_id>/register")
@student_required
def register_event(event_id):
    from sqlalchemy.exc import IntegrityError

    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    event = CampusEvent.query.filter_by(
        id=event_id,
        institution_id=current_user.institution_id,
        status="published",
    ).first_or_404()

    now = datetime.now()
    if event.starts_at <= now or event.registration_deadline <= now:
        flash("Registration for this event has closed.", "warning")
        return redirect(url_for("student.campus_events"))

    existing = EventRegistration.query.filter_by(
        event_id=event.id,
        student_profile_id=profile.id,
    ).first()

    if existing and existing.status in {"registered", "waitlisted", "attended"}:
        message = (
            "You are already on the event waitlist."
            if existing.status == "waitlisted"
            else "You are already registered for this event."
        )
        flash(message, "info")
        return redirect(url_for("student.campus_events"))

    registered_count = EventRegistration.query.filter_by(
        event_id=event.id,
        status="registered",
    ).count()

    is_full = (
        event.capacity is not None
        and registered_count >= event.capacity
    )
    new_status = "waitlisted" if is_full else "registered"

    if existing:
        existing.status = new_status
        existing.registered_at = now
        existing.attended_at = None
    else:
        db.session.add(EventRegistration(
            event_id=event.id,
            student_profile_id=profile.id,
            status=new_status,
        ))

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Your registration could not be completed. Please try again.", "warning")
        return redirect(url_for("student.campus_events"))

    if is_full:
        flash("The event is full. You have been added to its waitlist.", "info")
    else:
        flash("You are registered for the event.", "success")

    return redirect(url_for("student.campus_events"))


@student_bp.post("/events/<int:event_id>/cancel")
@student_required
def cancel_event_registration(event_id):
    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    registration = EventRegistration.query.filter_by(
        event_id=event_id,
        student_profile_id=profile.id,
    ).first_or_404()

    if registration.status not in {"registered", "waitlisted"}:
        flash("This registration can no longer be cancelled.", "warning")
        return redirect(url_for("student.campus_events"))

    was_registered = registration.status == "registered"
    registration.status = "cancelled"
    db.session.flush()

    if was_registered:
        event = CampusEvent.query.filter_by(
            id=event_id,
            institution_id=current_user.institution_id,
        ).first()

        if event and event.capacity is not None:
            registered_count = EventRegistration.query.filter_by(
                event_id=event.id,
                status="registered",
            ).count()

            if registered_count < event.capacity:
                next_registration = (
                    EventRegistration.query
                    .filter_by(event_id=event.id, status="waitlisted")
                    .order_by(EventRegistration.registered_at.asc())
                    .first()
                )
                if next_registration:
                    next_registration.status = "registered"

    db.session.commit()
    flash("Your event registration has been cancelled.", "success")
    return redirect(url_for("student.campus_events"))


@student_bp.route("/achievements")
@student_required
def my_achievements():
    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    awards = (
        StudentAchievement.query
        .join(Achievement)
        .filter(
            StudentAchievement.student_profile_id == profile.id,
            Achievement.institution_id == current_user.institution_id,
        )
        .order_by(StudentAchievement.awarded_at.desc())
        .all()
    )

    return render_template("student/achievements.html", awards=awards)


# Student event feedback
@student_bp.route("/events/<int:event_id>/feedback", methods=["GET", "POST"])
@student_required
def event_feedback(event_id):
    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    registration = (
        EventRegistration.query
        .join(CampusEvent)
        .filter(
            EventRegistration.event_id == event_id,
            EventRegistration.student_profile_id == profile.id,
            EventRegistration.status == "attended",
            CampusEvent.institution_id == current_user.institution_id,
        )
        .first_or_404()
    )

    if registration.event.ends_at > datetime.now():
        flash("Feedback will be available after the event.", "info")
        return redirect(url_for("student.campus_events"))

    if request.method == "POST":
        try:
            rating = int(request.form.get("rating", ""))
        except (TypeError, ValueError):
            rating = 0

        comment = request.form.get("comment", "").strip()

        if rating not in range(1, 6):
            flash("Please select a rating from 1 to 5.", "danger")
        elif len(comment) > 2000:
            flash("Feedback must not exceed 2,000 characters.", "danger")
        else:
            registration.feedback_rating = rating
            registration.feedback_comment = comment or None
            registration.feedback_submitted_at = datetime.now(timezone.utc).replace(tzinfo=None)
            db.session.commit()
            flash("Thank you! Your event feedback has been submitted.", "success")
            return redirect(url_for("student.campus_events"))

    return render_template(
        "student/event_feedback.html",
        registration=registration,
    )



# ---------------------------------------------------------
# Student Skill Passport
# ---------------------------------------------------------

@student_bp.route("/skills", methods=["GET", "POST"])
@student_required
def skill_passport():
    from app.models import StudentProfile, StudentSkill

    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    if request.method == "POST":
        name = request.form.get("skill_name", "").strip()
        category = request.form.get("category", "technical").strip()
        proficiency = request.form.get("proficiency", "").strip()
        description = request.form.get("description", "").strip()
        evidence_url = request.form.get("evidence_url", "").strip()
        evidence_type = request.form.get("evidence_type", "portfolio").strip()

        try:
            years = float(request.form.get("years_experience", "0") or 0)
        except (TypeError, ValueError):
            years = -1

        if not name or len(name) > 100:
            flash("Enter a valid skill name (maximum 100 characters).", "danger")
        elif category not in {"technical", "software", "hardware", "professional", "other"}:
            flash("Select a valid skill category.", "danger")
        elif proficiency not in {"beginner", "intermediate", "advanced", "expert"}:
            flash("Select a valid proficiency level.", "danger")
        elif years < 0 or years > 50:
            flash("Enter experience between 0 and 50 years.", "danger")
        elif len(description) > 1000:
            flash("The skill description is too long.", "danger")
        elif len(evidence_url) > 500 or (
            evidence_url and not evidence_url.startswith("https://")
        ):
            flash("Evidence links must use HTTPS.", "danger")
        elif evidence_type not in {"portfolio", "certificate", "project", "assessment", "other"}:
            flash("Select a valid evidence type.", "danger")
        else:
            skill = StudentSkill(
                student_profile_id=profile.id,
                skill_name=name,
                category=category,
                proficiency=proficiency,
                years_experience=years,
                description=description or None,
                evidence_url=evidence_url or None,
                evidence_type=evidence_type,
                verification_status="pending",
            )
            db.session.add(skill)
            db.session.commit()
            flash("Skill added. Submit evidence for administrator verification.", "success")
            return redirect(url_for("student.skill_passport"))

    skills = (
        StudentSkill.query
        .filter_by(student_profile_id=profile.id)
        .order_by(StudentSkill.created_at.desc())
        .all()
    )

    return render_template("student/skills.html", skills=skills)


@student_bp.post("/skills/<int:skill_id>/delete")
@student_required
def delete_skill(skill_id):
    from app.models import StudentProfile, StudentSkill

    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first_or_404()

    skill = StudentSkill.query.filter_by(
        id=skill_id,
        student_profile_id=profile.id,
    ).first_or_404()

    db.session.delete(skill)
    db.session.commit()
    flash("Skill removed from your Skill Passport.", "success")
    return redirect(url_for("student.skill_passport"))


# Public digital badge verification. No student contact information is exposed.
@student_bp.get("/badges/verify/<string:verification_code>")
def verify_badge(verification_code):
    from app.models import StudentAchievement

    badge = StudentAchievement.query.filter_by(
        verification_code=verification_code
    ).first_or_404()

    return render_template(
        "student/badge_verification.html",
        badge=badge,
    )



# =========================================================
# Student Technical Assessments
# =========================================================

@student_bp.get("/assessments")
@student_required
def available_assessments():
    from app.models import TechnicalAssessment, AssessmentAttempt

    profile = current_user.student_profile
    if profile is None:
        abort(403)

    assessments = TechnicalAssessment.query.filter_by(
        institution_id=current_user.institution_id,
        status="published",
    ).order_by(TechnicalAssessment.published_at.desc()).all()

    attempts = AssessmentAttempt.query.filter_by(
        student_profile_id=profile.id
    ).order_by(AssessmentAttempt.started_at.desc()).all()

    latest = {}
    counts = {}
    for attempt in attempts:
        counts[attempt.assessment_id] = counts.get(attempt.assessment_id, 0) + 1
        latest.setdefault(attempt.assessment_id, attempt)

    return render_template(
        "student/assessments.html",
        assessments=assessments,
        latest=latest,
        counts=counts,
    )


@student_bp.post("/assessments/<int:assessment_id>/start")
@student_required
def start_assessment(assessment_id):
    import json
    import uuid
    import random
    from datetime import datetime, timedelta
    from app.models import TechnicalAssessment, AssessmentAttempt

    profile = current_user.student_profile
    if profile is None:
        abort(403)

    assessment = TechnicalAssessment.query.filter_by(
        id=assessment_id,
        institution_id=current_user.institution_id,
        status="published",
    ).first_or_404()

    completed_count = AssessmentAttempt.query.filter(
        AssessmentAttempt.assessment_id == assessment.id,
        AssessmentAttempt.student_profile_id == profile.id,
        AssessmentAttempt.status != "in_progress",
    ).count()

    active = AssessmentAttempt.query.filter_by(
        assessment_id=assessment.id,
        student_profile_id=profile.id,
        status="in_progress",
    ).first()

    if active:
        return redirect(url_for("student.take_assessment", attempt_id=active.id))

    total_attempts = AssessmentAttempt.query.filter_by(
        assessment_id=assessment.id,
        student_profile_id=profile.id,
    ).count()

    if total_attempts >= assessment.max_attempts:
        flash("You have used all attempts for this assessment.", "warning")
        return redirect(url_for("student.available_assessments"))

    questions = list(assessment.questions)
    if not questions:
        flash("This assessment has no questions.", "danger")
        return redirect(url_for("student.available_assessments"))

    if assessment.randomize_questions:
        random.shuffle(questions)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    attempt = AssessmentAttempt(
        assessment_id=assessment.id,
        student_profile_id=profile.id,
        attempt_number=total_attempts + 1,
        question_order_json=json.dumps([q.id for q in questions]),
        started_at=now,
        deadline_at=now + timedelta(minutes=assessment.duration_minutes),
        total_marks=sum(q.marks for q in questions),
        status="in_progress",
        verification_code=str(uuid.uuid4()),
    )
    db.session.add(attempt)
    db.session.commit()

    return redirect(url_for("student.take_assessment", attempt_id=attempt.id))


@student_bp.route("/assessments/attempt/<int:attempt_id>", methods=["GET", "POST"])
@student_required
def take_assessment(attempt_id):
    import json
    from datetime import datetime
    from app.models import AssessmentAttempt, AssessmentAnswer, AssessmentQuestion

    profile = current_user.student_profile
    if profile is None:
        abort(403)

    attempt = AssessmentAttempt.query.filter_by(
        id=attempt_id,
        student_profile_id=profile.id,
    ).first_or_404()

    if attempt.status != "in_progress":
        flash("This attempt has already been submitted.", "warning")
        return redirect(url_for("student.assessment_result", attempt_id=attempt.id))

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    expired = now >= attempt.deadline_at

    if request.method == "POST" or expired:
        question_ids = json.loads(attempt.question_order_json)
        questions = AssessmentQuestion.query.filter(
            AssessmentQuestion.id.in_(question_ids),
            AssessmentQuestion.assessment_id == attempt.assessment_id,
        ).all()
        by_id = {q.id: q for q in questions}

        for question_id in question_ids:
            question = by_id.get(question_id)
            if question is None:
                continue

            submitted = request.form.get(f"answer_{question_id}", "").strip() if not expired else ""
            answer = AssessmentAnswer(
                attempt_id=attempt.id,
                question_id=question_id,
                answer_text=submitted[:10000] or None,
            )

            if question.question_type == "mcq":
                answer.marks_awarded = (
                    question.marks
                    if submitted.upper() == (question.correct_answer or "").upper()
                    else 0
                )
            else:
                answer.marks_awarded = None

            db.session.add(answer)

        attempt.submitted_at = now
        has_descriptive = any(
            by_id[qid].question_type == "descriptive"
            for qid in question_ids if qid in by_id
        )

        if has_descriptive:
            attempt.status = "manual_review"
        else:
            attempt.score = sum(
                a.marks_awarded or 0
                for a in db.session.new
                if isinstance(a, AssessmentAnswer)
            )
            attempt.total_marks = sum(
                by_id[qid].marks for qid in question_ids if qid in by_id
            )
            percentage = (
                attempt.score / attempt.total_marks * 100
                if attempt.total_marks else 0
            )
            attempt.passed = percentage >= attempt.assessment.pass_percentage
            attempt.status = "graded"
            attempt.graded_at = now

        db.session.commit()
        flash(
            "Time expired. Your attempt was submitted."
            if expired else "Your assessment was submitted successfully.",
            "warning" if expired else "success",
        )
        return redirect(url_for("student.assessment_result", attempt_id=attempt.id))

    question_ids = json.loads(attempt.question_order_json)
    questions = AssessmentQuestion.query.filter(
        AssessmentQuestion.id.in_(question_ids),
        AssessmentQuestion.assessment_id == attempt.assessment_id,
    ).all()
    by_id = {q.id: q for q in questions}
    ordered_questions = [by_id[qid] for qid in question_ids if qid in by_id]

    return render_template(
        "student/take_assessment.html",
        attempt=attempt,
        questions=ordered_questions,
    )


@student_bp.get("/assessments/result/<int:attempt_id>")
@student_required
def assessment_result(attempt_id):
    from app.models import AssessmentAttempt

    profile = current_user.student_profile
    if profile is None:
        abort(403)

    attempt = AssessmentAttempt.query.filter_by(
        id=attempt_id,
        student_profile_id=profile.id,
    ).first_or_404()

    if attempt.status == "in_progress":
        return redirect(url_for("student.take_assessment", attempt_id=attempt.id))

    return render_template("student/assessment_result.html", attempt=attempt)




@student_bp.get("/assessments/verify/<string:verification_code>")
def verify_assessment_credential(verification_code):
    from app.models import AssessmentAttempt, TechnicalAssessment

    attempt = (
        AssessmentAttempt.query
        .join(TechnicalAssessment)
        .filter(
            AssessmentAttempt.verification_code == verification_code,
            AssessmentAttempt.status == "graded",
            AssessmentAttempt.passed.is_(True),
        )
        .first_or_404()
    )
    return render_template(
        "student/assessment_credential.html",
        attempt=attempt,
    )



# ============================================================
# STUDENT RECRUITMENT PROGRESS TRACKER
# ============================================================

@student_bp.route("/recruitment-progress")
@student_required
def recruitment_progress():
    from app.models import (
        StudentProfile,
        StudentApplication,
        RecruitmentOpportunity,
        RecruitmentRound,
        CandidateRoundEvaluation,
    )

    profile = StudentProfile.query.filter_by(
        user_id=current_user.id
    ).first()

    if not profile:
        flash(
            "Complete your student profile to view recruitment progress.",
            "warning",
        )
        return redirect(url_for("student.dashboard"))

    applications = (
        StudentApplication.query
        .filter_by(student_profile_id=profile.id)
        .order_by(StudentApplication.submitted_at.desc())
        .all()
    )

    progress_items = []

    for application in applications:
        opportunity = RecruitmentOpportunity.query.get(
            application.opportunity_id
        )

        if not opportunity:
            continue

        # Draft stages are internal recruiter planning and must not
        # appear in the student's published recruitment timeline.
        rounds = (
            RecruitmentRound.query
            .filter_by(opportunity_id=opportunity.id)
            .filter(RecruitmentRound.status.in_(("open", "closed")))
            .order_by(RecruitmentRound.position.asc())
            .all()
        )

        evaluations = {
            item.recruitment_round_id: item
            for item in CandidateRoundEvaluation.query.filter_by(
                application_id=application.id
            ).all()
        }

        progress_items.append({
            "application": application,
            "opportunity": opportunity,
            "rounds": rounds,
            "evaluations": evaluations,
        })

    return render_template(
        "student/recruitment_progress.html",
        progress_items=progress_items,
    )


# ============================================================
# GRADIENT: STUDENT RECRUITMENT PROGRESS
# ============================================================

