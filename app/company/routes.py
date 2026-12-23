from app.security.tenant_guard import register_company_tenant_guard
from functools import wraps
from datetime import date, timezone

from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request, url_for, send_file
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.document_storage import resolve_resume_path
from app.models import (
    CompanyProfile,
    RecruitmentOpportunity,
    StudentApplication,
    StudentProfile,
    StudentProfileDetails,
    User,
)

company_bp = Blueprint("company", __name__, url_prefix="/company")


def company_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        if current_user.role != "company":
            abort(403)

        profile = current_user.company_profile

        if profile is None or profile.verification_status != "verified":
            flash(
                "Your company must be verified before accessing the recruiter portal.",
                "warning",
            )
            return redirect(url_for("auth.company_pending"))

        return view(*args, **kwargs)

    return wrapped_view


@company_bp.route("/dashboard")
@company_required
def dashboard():
    student_count = StudentProfile.query.join(
        User, StudentProfile.user_id == User.id
    ).filter(User.account_status == "active", User.role == "student", User.institution_id == current_user.institution_id).count()

    opportunity_count = RecruitmentOpportunity.query.filter_by(
        company_profile_id=current_user.company_profile.id
    ).count()
    return render_template(
        "company/dashboard.html",
        company=current_user.company_profile,
        student_count=student_count,
        opportunity_count=opportunity_count,
    )


@company_bp.route("/students")
@company_required
def students():
    search = request.args.get("q", "").strip()
    department = request.args.get("department", "").strip()
    graduation_year = request.args.get("graduation_year", "").strip()

    query = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .outerjoin(
            StudentProfileDetails,
            StudentProfileDetails.student_profile_id == StudentProfile.id,
        )
        .filter(
            User.account_status == "active",
            User.role == "student",
            User.institution_id == current_user.institution_id,
        )
    )

    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                User.full_name.ilike(term),
                StudentProfile.department.ilike(term),
                StudentProfile.programme.ilike(term),
                StudentProfileDetails.technical_skills.ilike(term),
                StudentProfileDetails.interests.ilike(term),
                StudentProfileDetails.career_interests.ilike(term),
            )
        )

    if department:
        query = query.filter(StudentProfile.department == department)

    if graduation_year:
        try:
            query = query.filter(
                StudentProfile.graduation_year == int(graduation_year)
            )
        except ValueError:
            flash("Invalid graduation year filter.", "warning")

    student_profiles = query.order_by(User.full_name.asc()).all()

    departments = [
        value[0]
        for value in db.session.query(StudentProfile.department)
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            User.account_status == "active",
            User.role == "student",
            User.institution_id == current_user.institution_id,
            StudentProfile.department.isnot(None),
            StudentProfile.department != "",
        )
        .distinct()
        .order_by(StudentProfile.department)
        .all()
    ]

    graduation_years = [
        value[0]
        for value in db.session.query(StudentProfile.graduation_year)
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            User.account_status == "active",
            User.role == "student",
            User.institution_id == current_user.institution_id,
            StudentProfile.graduation_year.isnot(None),
        )
        .distinct()
        .order_by(StudentProfile.graduation_year.desc())
        .all()
    ]

    return render_template(
        "company/students.html",
        students=student_profiles,
        search=search,
        selected_department=department,
        selected_year=graduation_year,
        departments=departments,
        graduation_years=graduation_years,
    )


@company_bp.route("/students/<int:student_profile_id>/portfolio")
@company_required
def student_portfolio(student_profile_id):
    profile = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            StudentProfile.id == student_profile_id,
            User.role == "student",
            User.account_status == "active",
            User.institution_id == current_user.institution_id,
        )
        .first_or_404()
    )

    return render_template(
        "company/student_portfolio.html",
        profile=profile,
        details=profile.details,
        projects=profile.projects,
        experiences=profile.experiences,
    )


# ---------------------------------------------------------------------------
# Company recruitment opportunities
# ---------------------------------------------------------------------------

OPPORTUNITY_ROLE_TYPES = {
    "internship",
    "full_time",
    "graduate",
    "part_time",
    "contract",
}

OPPORTUNITY_WORK_MODES = {
    "onsite",
    "hybrid",
    "remote",
}


def _opportunity_form_values():
    """Read and validate company-submitted opportunity fields."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    role_type = request.form.get("role_type", "").strip().lower()
    location = request.form.get("location", "").strip()
    work_mode = request.form.get("work_mode", "onsite").strip().lower()
    compensation = request.form.get("compensation", "").strip()
    deadline_text = request.form.get("application_deadline", "").strip()

    departments = request.form.get("eligible_departments", "").strip()
    years_text = request.form.get("eligible_graduation_years", "").strip()
    required_skills = request.form.get("required_skills", "").strip()
    preferred_skills = request.form.get("preferred_skills", "").strip()

    errors = []

    if not title or len(title) > 180:
        errors.append("Enter a title between 1 and 180 characters.")

    if not description:
        errors.append("Enter an opportunity description.")

    if role_type not in OPPORTUNITY_ROLE_TYPES:
        errors.append("Select a valid role type.")

    if work_mode not in OPPORTUNITY_WORK_MODES:
        errors.append("Select a valid work mode.")

    try:
        deadline = date.fromisoformat(deadline_text)
        if deadline < date.today():
            errors.append("The application deadline cannot be in the past.")
    except ValueError:
        deadline = None
        errors.append("Enter a valid application deadline.")

    try:
        min_cgpa = float(request.form.get("min_cgpa", "0"))
        if not 0 <= min_cgpa <= 10:
            errors.append("Minimum CGPA must be between 0 and 10.")
    except (TypeError, ValueError):
        min_cgpa = 0
        errors.append("Enter a valid minimum CGPA.")

    try:
        max_backlogs = int(request.form.get("max_active_backlogs", "0"))
        if max_backlogs < 0:
            errors.append("Maximum active backlogs cannot be negative.")
    except (TypeError, ValueError):
        max_backlogs = 0
        errors.append("Enter a valid maximum backlog count.")

    years = []
    if years_text:
        try:
            years = [int(item.strip()) for item in years_text.split(",") if item.strip()]
            if not years or any(year < 2000 or year > 2100 for year in years):
                raise ValueError
        except ValueError:
            errors.append("Enter graduation years as comma-separated years, e.g. 2027, 2028.")

    if errors:
        for error in errors:
            flash(error, "danger")
        return None

    return {
        "title": title,
        "description": description,
        "role_type": role_type,
        "location": location or None,
        "work_mode": work_mode,
        "compensation": compensation or None,
        "application_deadline": deadline,
        "eligible_departments": departments or None,
        "eligible_graduation_years": (
            ",".join(str(year) for year in sorted(set(years))) if years else None
        ),
        "min_cgpa": min_cgpa,
        "max_active_backlogs": max_backlogs,
        "required_skills": required_skills or None,
        "preferred_skills": preferred_skills or None,
    }


@company_bp.route("/opportunities")
@company_required
def opportunities():
    items = (
        RecruitmentOpportunity.query
        .filter_by(company_profile_id=current_user.company_profile.id)
        .order_by(RecruitmentOpportunity.created_at.desc())
        .all()
    )
    return render_template("company/opportunities.html", opportunities=items)


@company_bp.route("/opportunities/new", methods=["GET", "POST"])
@company_required
def create_opportunity():
    if request.method == "POST":
        values = _opportunity_form_values()
        if values is not None:
            opportunity = RecruitmentOpportunity(
                company_profile_id=current_user.company_profile.id,
                **values,
                status="pending",
            )
            db.session.add(opportunity)
            db.session.commit()
            flash(
                "Opportunity submitted successfully. It is awaiting placement-cell review.",
                "success",
            )
            return redirect(url_for("company.opportunities"))

    return render_template(
        "company/opportunity_form.html",
        opportunity=None,
        page_heading="Create opportunity",
        today=date.today().isoformat(),
    )


@company_bp.route("/opportunities/<int:opportunity_id>/edit", methods=["GET", "POST"])
@company_required
def edit_opportunity(opportunity_id):
    opportunity = RecruitmentOpportunity.query.filter_by(
        id=opportunity_id,
        company_profile_id=current_user.company_profile.id,
    ).first_or_404()

    if opportunity.status == "closed":
        flash("Closed opportunities cannot be edited.", "warning")
        return redirect(url_for("company.opportunities"))

    if request.method == "POST":
        values = _opportunity_form_values()
        if values is not None:
            for field, value in values.items():
                setattr(opportunity, field, value)

            # Every edit requires fresh admin approval.
            opportunity.status = "pending"
            opportunity.reviewed_by = None
            opportunity.reviewed_at = None
            opportunity.rejection_reason = None

            db.session.commit()
            flash(
                "Opportunity updated and resubmitted for admin review.",
                "success",
            )
            return redirect(url_for("company.opportunities"))

    return render_template(
        "company/opportunity_form.html",
        opportunity=opportunity,
        page_heading="Edit opportunity",
        today=date.today().isoformat(),
    )


@company_bp.route("/opportunities/<int:opportunity_id>/delete", methods=["POST"])
@company_required
def delete_opportunity(opportunity_id):
    opportunity = RecruitmentOpportunity.query.filter_by(
        id=opportunity_id,
        company_profile_id=current_user.company_profile.id,
    ).first_or_404()

    db.session.delete(opportunity)
    db.session.commit()

    flash("Opportunity deleted successfully.", "success")
    return redirect(url_for("company.opportunities"))


# Recruiter applicant management


@company_bp.get("/applications/<int:application_id>/resume")
@company_required
def download_application_resume(application_id):
    application = (
        StudentApplication.query
        .join(
            RecruitmentOpportunity,
            StudentApplication.opportunity_id == RecruitmentOpportunity.id,
        )
        .join(
            StudentProfile,
            StudentApplication.student_profile_id == StudentProfile.id,
        )
        .join(
            User,
            StudentProfile.user_id == User.id,
        )
        .filter(
            StudentApplication.id == application_id,
            RecruitmentOpportunity.company_profile_id == current_user.company_profile.id,
            User.institution_id == current_user.institution_id,
            User.role == "student",
            User.account_status == "active",
        )
        .first_or_404()
    )

    if not application.resume_storage_name:
        abort(404)

    try:
        path = resolve_resume_path(application.resume_storage_name)
    except (ValueError, FileNotFoundError):
        abort(404)

    return send_file(
        path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=application.resume_original_filename or "resume.pdf",
    )

@company_bp.route("/applicants")
@company_required

def applicants():
    company_id = current_user.company_profile.id

    records = (
        StudentApplication.query
        .join(
            RecruitmentOpportunity,
            StudentApplication.opportunity_id == RecruitmentOpportunity.id,
        )
        .join(
            StudentProfile,
            StudentApplication.student_profile_id == StudentProfile.id,
        )
        .join(
            User,
            StudentProfile.user_id == User.id,
        )
        .filter(
            RecruitmentOpportunity.company_profile_id == company_id,
            User.institution_id == current_user.institution_id,
            User.role == "student",
            User.account_status == "active",
        )
        .order_by(StudentApplication.submitted_at.desc())
        .all()
    )

    return render_template(
        "company/applicants.html",
        applications=records,
    )


@company_bp.route(
    "/applications/<int:application_id>/status",
    methods=["POST"],
)
@company_required
def update_application_status(application_id):
    company_id = current_user.company_profile.id

    application = (
        StudentApplication.query
        .join(
            RecruitmentOpportunity,
            StudentApplication.opportunity_id == RecruitmentOpportunity.id,
        )
        .filter(
            StudentApplication.id == application_id,
            RecruitmentOpportunity.company_profile_id == company_id,
        )
        .first_or_404()
    )

    new_status = request.form.get("status", "").strip()
    allowed_statuses = {
        "under_review",
        "shortlisted",
        "rejected",
        "selected",
    }

    if new_status not in allowed_statuses:
        flash("Invalid application status.", "danger")
        return redirect(url_for("company.applicants"))

    if application.status in {"withdrawn", "rejected", "selected"}:
        flash("This application is already closed and cannot be updated.", "warning")
        return redirect(url_for("company.applicants"))

    if new_status == "selected" and application.status != "shortlisted":
        flash("Only shortlisted applicants can be marked as selected.", "warning")
        return redirect(url_for("company.applicants"))

    recruiter_notes = request.form.get("recruiter_notes", "").strip()

    if len(recruiter_notes) > 2000:
        flash("Recruiter notes cannot exceed 2,000 characters.", "danger")
        return redirect(url_for("company.applicants"))

    application.status = new_status
    application.recruiter_notes = recruiter_notes or None

    db.session.commit()

    flash("Application status updated successfully.", "success")
    return redirect(url_for("company.applicants"))


# ---------------------------------------------------------------------
# Interview scheduling and recruiter interview management
# ---------------------------------------------------------------------

from datetime import datetime

from app.models import InterviewSchedule, Notification


@company_bp.route("/interviews")
@company_required
def interviews():
    company_id = current_user.company_profile.id

    shortlisted_applications = (
        StudentApplication.query
        .join(
            RecruitmentOpportunity,
            StudentApplication.opportunity_id == RecruitmentOpportunity.id,
        )
        .filter(
            RecruitmentOpportunity.company_profile_id == company_id,
            StudentApplication.status == "shortlisted",
        )
        .order_by(StudentApplication.submitted_at.desc())
        .all()
    )

    interview_records = (
        InterviewSchedule.query
        .join(StudentApplication)
        .join(RecruitmentOpportunity)
        .filter(RecruitmentOpportunity.company_profile_id == company_id)
        .order_by(InterviewSchedule.scheduled_at.asc())
        .all()
    )

    return render_template(
        "company/interviews.html",
        shortlisted_applications=shortlisted_applications,
        interviews=interview_records,
    )


@company_bp.route(
    "/applications/<int:application_id>/interviews",
    methods=["POST"],
)
@company_required
def schedule_interview(application_id):
    company_id = current_user.company_profile.id

    application = (
        StudentApplication.query
        .join(RecruitmentOpportunity)
        .filter(
            StudentApplication.id == application_id,
            RecruitmentOpportunity.company_profile_id == company_id,
        )
        .first_or_404()
    )

    if application.status != "shortlisted":
        flash("Only shortlisted applicants can be scheduled for interviews.", "warning")
        return redirect(url_for("company.interviews"))

    scheduled_value = request.form.get("scheduled_at", "").strip()
    try:
        scheduled_at = datetime.fromisoformat(scheduled_value)
    except (TypeError, ValueError):
        flash("Please provide a valid interview date and time.", "danger")
        return redirect(url_for("company.interviews"))

    if scheduled_at <= datetime.now():
        flash("The interview must be scheduled for a future date and time.", "danger")
        return redirect(url_for("company.interviews"))

    try:
        duration = int(request.form.get("duration_minutes", "30"))
    except (TypeError, ValueError):
        duration = 0

    if duration < 15 or duration > 240:
        flash("Interview duration must be between 15 and 240 minutes.", "danger")
        return redirect(url_for("company.interviews"))

    mode = request.form.get("mode", "online").strip().lower()
    if mode not in {"online", "onsite", "phone"}:
        flash("Please select a valid interview mode.", "danger")
        return redirect(url_for("company.interviews"))

    title = request.form.get("title", "Interview").strip() or "Interview"
    details = request.form.get("meeting_details", "").strip()
    instructions = request.form.get("instructions", "").strip()

    if len(title) > 180 or len(details) > 1000 or len(instructions) > 3000:
        flash("One or more interview fields exceed the allowed length.", "danger")
        return redirect(url_for("company.interviews"))

    if mode == "online" and not details.startswith(("https://", "http://")):
        flash("For an online interview, provide a valid meeting URL.", "danger")
        return redirect(url_for("company.interviews"))

    if mode == "onsite" and not details:
        flash("Please provide the interview venue for an on-site interview.", "danger")
        return redirect(url_for("company.interviews"))

    interview = InterviewSchedule(
        application_id=application.id,
        scheduled_by_user_id=current_user.id,
        title=title,
        scheduled_at=scheduled_at,
        duration_minutes=duration,
        mode=mode,
        meeting_details=details or None,
        instructions=instructions or None,
        status="scheduled",
    )
    db.session.add(interview)

    notification = Notification(
        user_id=application.student.user_id,
        title="Interview scheduled",
        message=(
            f"{title} for "
            f"{application.opportunity.title} has been scheduled."
        ),
        category="interview",
        link="/student/interviews",
    )
    db.session.add(notification)
    db.session.commit()

    flash("Interview scheduled and student notified successfully.", "success")
    return redirect(url_for("company.interviews"))


@company_bp.route(
    "/interviews/<int:interview_id>/update",
    methods=["POST"],
)
@company_required
def update_interview(interview_id):
    company_id = current_user.company_profile.id

    interview = (
        InterviewSchedule.query
        .join(StudentApplication)
        .join(RecruitmentOpportunity)
        .filter(
            InterviewSchedule.id == interview_id,
            RecruitmentOpportunity.company_profile_id == company_id,
        )
        .first_or_404()
    )

    if interview.status != "scheduled":
        flash("Only scheduled interviews can be updated.", "warning")
        return redirect(url_for("company.interviews"))

    new_status = request.form.get("status", "scheduled").strip().lower()
    if new_status not in {"scheduled", "completed", "cancelled"}:
        flash("Invalid interview status.", "danger")
        return redirect(url_for("company.interviews"))

    scheduled_value = request.form.get("scheduled_at", "").strip()
    if scheduled_value:
        try:
            new_time = datetime.fromisoformat(scheduled_value)
        except ValueError:
            flash("Please provide a valid interview date and time.", "danger")
            return redirect(url_for("company.interviews"))

        if new_time <= datetime.now() and new_status == "scheduled":
            flash("A rescheduled interview must be in the future.", "danger")
            return redirect(url_for("company.interviews"))

        interview.scheduled_at = new_time

    interview.status = new_status

    notification_title = (
        "Interview cancelled"
        if new_status == "cancelled"
        else "Interview updated"
    )
    notification_message = (
        f"The interview for {interview.application.opportunity.title} "
        f"has been {new_status}."
    )

    db.session.add(Notification(
        user_id=interview.application.student.user_id,
        title=notification_title,
        message=notification_message,
        category="interview",
        link="/student/interviews",
    ))

    db.session.commit()
    flash("Interview updated and student notified.", "success")
    return redirect(url_for("company.interviews"))


# ---------------------------------------------------------
# Recruiter view of verified student skills
# ---------------------------------------------------------

@company_bp.get("/students/<int:student_profile_id>/skills")
@company_required
def student_skills(student_profile_id):
    from app.models import StudentProfile, StudentSkill, User

    profile = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            StudentProfile.id == student_profile_id,
            User.institution_id == current_user.institution_id,
        )
        .first_or_404()
    )

    skills = (
        StudentSkill.query
        .filter_by(
            student_profile_id=profile.id,
            verification_status="verified",
        )
        .order_by(StudentSkill.skill_name.asc())
        .all()
    )

    return render_template(
        "company/student_skills.html",
        student=profile,
        skills=skills,
    )



# =========================================================
# Recruiter verified assessment results
# =========================================================

@company_bp.get("/students/<int:student_profile_id>/assessments")
@company_required
def student_assessment_results(student_profile_id):
    from app.models import StudentProfile, AssessmentAttempt, TechnicalAssessment

    student = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            StudentProfile.id == student_profile_id,
            User.institution_id == current_user.institution_id,
            User.role == "student",
        )
        .first_or_404()
    )

    results = (
        AssessmentAttempt.query
        .join(TechnicalAssessment)
        .filter(
            AssessmentAttempt.student_profile_id == student.id,
            AssessmentAttempt.status == "graded",
            AssessmentAttempt.passed.isnot(None),
            TechnicalAssessment.institution_id == current_user.institution_id,
        )
        .order_by(AssessmentAttempt.graded_at.desc())
        .all()
    )

    return render_template(
        "company/student_assessments.html",
        student=student,
        results=results,
    )



# ============================================================
# RECRUITMENT ROUNDS
# ============================================================

@company_bp.route(
    "/opportunities/<int:opportunity_id>/rounds",
    methods=["GET", "POST"],
)
@company_required
def recruitment_rounds(opportunity_id):
    from app.models import (
        CompanyProfile, RecruitmentOpportunity, RecruitmentRound,
    )
    from sqlalchemy.exc import IntegrityError
    from datetime import datetime

    company = CompanyProfile.query.filter_by(
        user_id=current_user.id
    ).first()

    if not company:
        abort(403)

    opportunity = RecruitmentOpportunity.query.filter_by(
        id=opportunity_id,
        company_profile_id=company.id,
    ).first_or_404()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        round_type = request.form.get("round_type", "other").strip().lower()

        allowed_types = {
            "aptitude", "coding", "technical", "group_discussion",
            "technical_interview", "hr_interview", "assessment", "other",
        }

        try:
            position = int(request.form.get("position", "1"))
            duration = int(request.form.get("duration_minutes", "60"))
        except (TypeError, ValueError):
            flash("Round position and duration must be valid numbers.", "danger")
            return redirect(url_for(
                "company.recruitment_rounds", opportunity_id=opportunity.id
            ))

        if not title or len(title) > 180:
            flash("Enter a valid round title.", "danger")
        elif round_type not in allowed_types:
            flash("Choose a valid round type.", "danger")
        elif position < 1 or duration < 1 or duration > 1440:
            flash("Check the round position and duration.", "danger")
        elif RecruitmentRound.query.filter_by(
            opportunity_id=opportunity.id, position=position
        ).first():
            flash("A round already exists at that position.", "warning")
        else:
            round_item = RecruitmentRound(
                opportunity_id=opportunity.id,
                title=title,
                description=description,
                round_type=round_type,
                position=position,
                duration_minutes=duration,
                status="draft",
                created_by_user_id=current_user.id,
            )
            db.session.add(round_item)
            try:
                db.session.commit()
                flash("Recruitment round created.", "success")
            except IntegrityError:
                db.session.rollback()
                flash("That round position is already in use.", "warning")

        return redirect(url_for(
            "company.recruitment_rounds", opportunity_id=opportunity.id
        ))

    rounds = RecruitmentRound.query.filter_by(
        opportunity_id=opportunity.id
    ).order_by(RecruitmentRound.position.asc()).all()

    return render_template(
        "company/recruitment_rounds.html",
        opportunity=opportunity,
        rounds=rounds,
    )


@company_bp.route(
    "/recruitment-rounds/<int:round_id>/status",
    methods=["POST"],
)
@company_required
def update_recruitment_round_status(round_id):
    from app.models import CompanyProfile, RecruitmentRound

    company = CompanyProfile.query.filter_by(
        user_id=current_user.id
    ).first()

    round_item = RecruitmentRound.query.get_or_404(round_id)

    if not company or round_item.opportunity.company_profile_id != company.id:
        abort(403)

    new_status = request.form.get("status", "").strip().lower()
    if new_status not in {"draft", "open", "closed"}:
        flash("Invalid round status.", "danger")
    else:
        round_item.status = new_status
        db.session.commit()
        flash("Round status updated.", "success")

    return redirect(url_for(
        "company.recruitment_rounds",
        opportunity_id=round_item.opportunity_id,
    ))


@company_bp.route(
    "/recruitment-rounds/<int:round_id>/candidates",
    methods=["GET"],
)
@company_required
def recruitment_round_candidates(round_id):
    from app.models import (
        CompanyProfile, RecruitmentRound, StudentApplication,
        StudentProfile, User, CandidateRoundEvaluation,
    )

    company = CompanyProfile.query.filter_by(
        user_id=current_user.id
    ).first()

    round_item = RecruitmentRound.query.get_or_404(round_id)

    if not company or round_item.opportunity.company_profile_id != company.id:
        abort(403)

    applications = (
        StudentApplication.query
        .filter_by(opportunity_id=round_item.opportunity_id)
        .join(StudentProfile, StudentApplication.student_profile_id == StudentProfile.id)
        .join(User, StudentProfile.user_id == User.id)
        .filter(User.institution_id == current_user.institution_id)
        .order_by(StudentApplication.submitted_at.asc())
        .all()
    )

    evaluations = {
        item.application_id: item
        for item in CandidateRoundEvaluation.query.filter_by(
            recruitment_round_id=round_item.id
        ).all()
    }

    return render_template(
        "company/recruitment_round_candidates.html",
        round_item=round_item,
        applications=applications,
        evaluations=evaluations,
    )


@company_bp.route(
    "/recruitment-rounds/<int:round_id>/evaluate/<int:application_id>",
    methods=["POST"],
)
@company_required
def evaluate_recruitment_candidate(round_id, application_id):
    import json
    import math
    from datetime import datetime

    from app.models import (
        CompanyProfile,
        RecruitmentRound,
        StudentApplication,
        StudentProfile,
        User,
        CandidateRoundEvaluation,
        Notification,
        AuditLog,
    )

    company = CompanyProfile.query.filter_by(
        user_id=current_user.id
    ).first()

    if not company:
        abort(403)

    round_item = RecruitmentRound.query.get_or_404(round_id)

    if round_item.opportunity.company_profile_id != company.id:
        abort(403)

    application = (
        StudentApplication.query
        .join(
            StudentProfile,
            StudentApplication.student_profile_id == StudentProfile.id,
        )
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            StudentApplication.id == application_id,
            StudentApplication.opportunity_id == round_item.opportunity_id,
            User.institution_id == current_user.institution_id,
            User.role == "student",
            User.account_status == "active",
        )
        .first_or_404()
    )

    if application.status == "withdrawn":
        flash("A withdrawn application cannot be evaluated.", "warning")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    if round_item.status != "open":
        flash("Only open recruitment rounds can be evaluated.", "warning")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    decision = request.form.get("decision", "").strip().lower()

    allowed_decisions = {
        "pending", "passed", "failed", "shortlisted",
        "rejected", "on_hold", "selected",
    }

    if decision not in allowed_decisions:
        flash("Invalid candidate decision.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    score_text = request.form.get("score", "").strip()
    maximum_text = request.form.get("maximum_score", "").strip()
    feedback = request.form.get("feedback", "").strip()

    score = None
    maximum_score = None

    try:
        if score_text:
            score = float(score_text)
        if maximum_text:
            maximum_score = float(maximum_text)
    except ValueError:
        flash("Scores must be valid numbers.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    if (
        score is not None
        and (not math.isfinite(score) or score < 0)
    ):
        flash("Enter a valid non-negative score.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    if (
        maximum_score is not None
        and (not math.isfinite(maximum_score) or maximum_score <= 0)
    ):
        flash("Maximum score must be greater than zero.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    if score is not None and maximum_score is None:
        flash("Enter a maximum score when providing a score.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    if (
        score is not None
        and maximum_score is not None
        and score > maximum_score
    ):
        flash("Score cannot exceed the maximum score.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    if len(feedback) > 5000:
        flash("Feedback cannot exceed 5000 characters.", "danger")
        return redirect(url_for(
            "company.recruitment_round_candidates",
            round_id=round_item.id,
        ))

    evaluation = CandidateRoundEvaluation.query.filter_by(
        recruitment_round_id=round_item.id,
        application_id=application.id,
    ).first()

    if evaluation is None:
        evaluation = CandidateRoundEvaluation(
            recruitment_round_id=round_item.id,
            application_id=application.id,
            evaluated_by_user_id=current_user.id,
        )
        db.session.add(evaluation)

    previous_decision = evaluation.decision

    evaluation.decision = decision
    evaluation.score = score
    evaluation.maximum_score = maximum_score
    evaluation.feedback = feedback
    evaluation.evaluated_by_user_id = current_user.id
    evaluation.evaluated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    # Synchronize the overall application status with the stage result.
    if decision in {"failed", "rejected"}:
        application.status = "rejected"
    elif decision == "selected":
        application.status = "selected"
    elif decision == "shortlisted":
        application.status = "shortlisted"
    elif decision in {"passed", "on_hold"}:
        if application.status == "submitted":
            application.status = "under_review"

    # Use the actual StudentApplication.student_profile_id relationship.
    student_profile = StudentProfile.query.filter_by(
        id=application.student_profile_id
    ).first()

    # Notify only when a decision is first recorded or actually changes.
    if (
        student_profile
        and decision != "pending"
        and previous_decision != decision
    ):
        db.session.add(Notification(
            user_id=student_profile.user_id,
            title="Recruitment round update",
            message=(
                f"Your result for '{round_item.title}' in "
                f"'{round_item.opportunity.title}' is: "
                f"{decision.replace('_', ' ').title()}."
            ),
            category="recruitment",
            link="/student/recruitment-progress",
        ))

    db.session.flush()

    db.session.add(AuditLog(
        institution_id=current_user.institution_id,
        user_id=current_user.id,
        action="recruitment_round_evaluation_updated",
        entity_type="CandidateRoundEvaluation",
        entity_id=evaluation.id,
        details=json.dumps({
            "application_id": application.id,
            "round_id": round_item.id,
            "decision": decision,
            "score": score,
            "maximum_score": maximum_score,
        }),
    ))

    try:
        db.session.commit()
        flash("Candidate evaluation saved successfully.", "success")
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Failed to save recruitment evaluation"
        )
        flash("The evaluation could not be saved. Please try again.", "danger")

    return redirect(url_for(
        "company.recruitment_round_candidates",
        round_id=round_item.id,
    ))

from flask import abort


# ============================================================
# GRADIENT: RECRUITMENT ROUND MANAGEMENT
# ============================================================





@company_bp.route(
    "/recruitment-rounds/<int:round_id>/candidates/<int:application_id>",
    methods=["POST"],
)
@company_required
def evaluate_recruitment_round(round_id, application_id):
    from app.models import CompanyProfile, RecruitmentRound

    company = CompanyProfile.query.filter_by(
        user_id=current_user.id
    ).first()

    if not company:
        abort(403)

    round_item = RecruitmentRound.query.get_or_404(round_id)

    if round_item.opportunity.company_profile_id != company.id:
        abort(403)

    flash(
        "Please use the current candidate evaluation form. "
        "Your existing recruitment records have been preserved.",
        "info",
    )

    return redirect(url_for(
        "company.recruitment_round_candidates",
        round_id=round_item.id,
    ))

register_company_tenant_guard(company_bp)
