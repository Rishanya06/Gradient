from datetime import date, datetime, timezone
from functools import wraps

from flask import (
    Blueprint, abort, flash, redirect, render_template,
    request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app.extensions import db
from app.models import CompanyProfile, RecruitmentOpportunity, User

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "admin":
            abort(403)

        if not current_user.institution_id:
            abort(403)

        return view(*args, **kwargs)

    return wrapped


def _institution_companies():
    return (
        select(CompanyProfile)
        .join(User, CompanyProfile.user_id == User.id)
        .where(User.institution_id == current_user.institution_id)
    )


def _institution_opportunities():
    return (
        select(RecruitmentOpportunity)
        .join(
            CompanyProfile,
            RecruitmentOpportunity.company_profile_id == CompanyProfile.id,
        )
        .join(User, CompanyProfile.user_id == User.id)
        .where(User.institution_id == current_user.institution_id)
    )


@admin_bp.get("/dashboard")
@admin_required
def dashboard():
    company_counts = {}

    for status in ("pending", "verified", "rejected"):
        company_counts[status] = db.session.scalar(
            select(func.count())
            .select_from(CompanyProfile)
            .join(User, CompanyProfile.user_id == User.id)
            .where(
                User.institution_id == current_user.institution_id,
                CompanyProfile.verification_status == status,
            )
        ) or 0

    opportunity_counts = {}

    for status in ("pending", "approved", "rejected"):
        opportunity_counts[status] = db.session.scalar(
            select(func.count())
            .select_from(RecruitmentOpportunity)
            .join(
                CompanyProfile,
                RecruitmentOpportunity.company_profile_id == CompanyProfile.id,
            )
            .join(User, CompanyProfile.user_id == User.id)
            .where(
                User.institution_id == current_user.institution_id,
                RecruitmentOpportunity.status == status,
            )
        ) or 0

    return render_template(
        "admin/dashboard.html",
        pending_count=company_counts["pending"],
        verified_count=company_counts["verified"],
        rejected_count=company_counts["rejected"],
        pending_opportunity_count=opportunity_counts["pending"],
        approved_opportunity_count=opportunity_counts["approved"],
        rejected_opportunity_count=opportunity_counts["rejected"],
    )


@admin_bp.get("/companies")
@admin_required
def companies():
    records = db.session.execute(
        _institution_companies()
        .where(CompanyProfile.verification_status == "pending")
        .order_by(CompanyProfile.id.desc())
    ).scalars().all()

    return render_template("admin/companies.html", companies=records)


@admin_bp.post("/companies/<int:company_id>/approve")
@admin_required
def approve_company(company_id):
    company = db.session.execute(
        _institution_companies().where(CompanyProfile.id == company_id)
    ).scalar_one_or_none()

    if company is None:
        abort(404)

    if company.verification_status != "pending":
        flash("This company is no longer awaiting verification.", "warning")
        return redirect(url_for("admin.companies"))

    company.verification_status = "verified"
    db.session.commit()

    flash(f"{company.company_name} has been approved.", "success")
    return redirect(url_for("admin.companies"))


@admin_bp.post("/companies/<int:company_id>/reject")
@admin_required
def reject_company(company_id):
    company = db.session.execute(
        _institution_companies().where(CompanyProfile.id == company_id)
    ).scalar_one_or_none()

    if company is None:
        abort(404)

    if company.verification_status != "pending":
        flash("This company is no longer awaiting verification.", "warning")
        return redirect(url_for("admin.companies"))

    company.verification_status = "rejected"
    db.session.commit()

    flash(f"{company.company_name} has been rejected.", "info")
    return redirect(url_for("admin.companies"))


@admin_bp.get("/opportunities")
@admin_required
def opportunities():
    status = request.args.get("status", "pending").strip().lower()

    if status not in {"pending", "approved", "rejected"}:
        status = "pending"

    records = db.session.execute(
        _institution_opportunities()
        .where(RecruitmentOpportunity.status == status)
        .order_by(RecruitmentOpportunity.created_at.desc())
    ).scalars().all()

    return render_template(
        "admin/opportunities.html",
        opportunities=records,
        selected_status=status,
        today=date.today(),
    )


@admin_bp.post("/opportunities/<int:opportunity_id>/approve")
@admin_required
def approve_opportunity(opportunity_id):
    opportunity = db.session.execute(
        _institution_opportunities().where(
            RecruitmentOpportunity.id == opportunity_id
        )
    ).scalar_one_or_none()

    if opportunity is None:
        abort(404)

    if opportunity.status != "pending":
        flash("This opportunity is no longer awaiting review.", "warning")
        return redirect(url_for("admin.opportunities"))

    if opportunity.application_deadline < date.today():
        flash(
            "This opportunity cannot be approved because its application deadline has passed.",
            "warning",
        )
        return redirect(url_for("admin.opportunities"))

    opportunity.status = "approved"
    opportunity.rejection_reason = None
    opportunity.reviewed_by = current_user.id
    opportunity.reviewed_at = datetime.now(timezone.utc)

    db.session.commit()

    flash("Opportunity approved successfully.", "success")
    return redirect(url_for("admin.opportunities"))


@admin_bp.post("/opportunities/<int:opportunity_id>/reject")
@admin_required
def reject_opportunity(opportunity_id):
    opportunity = db.session.execute(
        _institution_opportunities().where(
            RecruitmentOpportunity.id == opportunity_id
        )
    ).scalar_one_or_none()

    if opportunity is None:
        abort(404)

    if opportunity.status != "pending":
        flash("This opportunity is no longer awaiting review.", "warning")
        return redirect(url_for("admin.opportunities"))

    reason = request.form.get("rejection_reason", "").strip()

    if len(reason) < 5 or len(reason) > 1000:
        flash(
            "Enter a rejection reason between 5 and 1000 characters.",
            "danger",
        )
        return redirect(url_for("admin.opportunities"))

    opportunity.status = "rejected"
    opportunity.rejection_reason = reason
    opportunity.reviewed_by = current_user.id
    opportunity.reviewed_at = datetime.now(timezone.utc)

    db.session.commit()

    flash("Opportunity rejected and feedback recorded.", "info")
    return redirect(url_for("admin.opportunities"))


# ---------------------------------------------------------------------
# Campus event administration
# ---------------------------------------------------------------------

from app.models import (
    CampusEvent, EventRegistration, Achievement, StudentAchievement,
    StudentProfile,
)


@admin_bp.route("/events", methods=["GET", "POST"])
@admin_required
def events_management():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "general").strip()
        location = request.form.get("location", "").strip()

        try:
            starts_at = datetime.fromisoformat(request.form.get("starts_at", ""))
            ends_at = datetime.fromisoformat(request.form.get("ends_at", ""))
            deadline = datetime.fromisoformat(
                request.form.get("registration_deadline", "")
            )
            capacity_value = request.form.get("capacity", "").strip()
            capacity = int(capacity_value) if capacity_value else None
        except (TypeError, ValueError):
            flash("Please enter valid event dates and capacity.", "danger")
            return redirect(url_for("admin.events_management"))

        if not title or not description:
            flash("Event title and description are required.", "danger")
            return redirect(url_for("admin.events_management"))

        if len(title) > 180 or len(description) > 10000:
            flash("Event information exceeds the permitted length.", "danger")
            return redirect(url_for("admin.events_management"))

        if starts_at <= datetime.now() or ends_at <= starts_at:
            flash("The event must have a valid future start and end time.", "danger")
            return redirect(url_for("admin.events_management"))

        if deadline > starts_at:
            flash("Registration must close before the event begins.", "danger")
            return redirect(url_for("admin.events_management"))

        if capacity is not None and capacity < 1:
            flash("Capacity must be a positive number.", "danger")
            return redirect(url_for("admin.events_management"))

        event = CampusEvent(
            institution_id=current_user.institution_id,
            created_by_user_id=current_user.id,
            title=title,
            description=description,
            category=category or "general",
            location=location or None,
            starts_at=starts_at,
            ends_at=ends_at,
            registration_deadline=deadline,
            capacity=capacity,
            status="published" if request.form.get("publish") == "yes" else "draft",
        )
        db.session.add(event)
        db.session.commit()
        flash("Event created successfully.", "success")
        return redirect(url_for("admin.events_management"))

    records = (
        CampusEvent.query
        .filter_by(institution_id=current_user.institution_id)
        .order_by(CampusEvent.starts_at.desc())
        .all()
    )
    return render_template("admin/events.html", events=records)


@admin_bp.post("/events/<int:event_id>/status")
@admin_required
def update_event_status(event_id):
    event = CampusEvent.query.filter_by(
        id=event_id,
        institution_id=current_user.institution_id,
    ).first_or_404()

    new_status = request.form.get("status", "").strip()
    if new_status not in {"draft", "published", "cancelled"}:
        abort(400)

    if new_status == "published" and event.starts_at <= datetime.now():
        flash("Past events cannot be published.", "warning")
        return redirect(url_for("admin.events_management"))

    event.status = new_status
    db.session.commit()
    flash("Event status updated.", "success")
    return redirect(url_for("admin.events_management"))


# ---------------------------------------------------------------------
# Achievement and badge administration
# ---------------------------------------------------------------------

@admin_bp.route("/achievements", methods=["GET", "POST"])
@admin_required
def achievements_management():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        badge_icon = request.form.get("badge_icon", "🏆").strip() or "🏆"

        if not title or not description or len(title) > 150:
            flash("Enter a valid achievement title and description.", "danger")
            return redirect(url_for("admin.achievements_management"))

        if len(description) > 3000 or len(badge_icon) > 60:
            flash("Achievement information is too long.", "danger")
            return redirect(url_for("admin.achievements_management"))

        db.session.add(Achievement(
            institution_id=current_user.institution_id,
            title=title,
            description=description,
            badge_icon=badge_icon,
        ))
        db.session.commit()
        flash("Achievement created successfully.", "success")
        return redirect(url_for("admin.achievements_management"))

    achievements = Achievement.query.filter_by(
        institution_id=current_user.institution_id
    ).order_by(Achievement.created_at.desc()).all()

    students = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .filter(User.institution_id == current_user.institution_id)
        .all()
    )

    awards = (
        StudentAchievement.query
        .join(Achievement)
        .filter(Achievement.institution_id == current_user.institution_id)
        .order_by(StudentAchievement.awarded_at.desc())
        .all()
    )

    return render_template(
        "admin/achievements.html",
        achievements=achievements,
        students=students,
        awards=awards,
    )


@admin_bp.post("/achievements/award")
@admin_required
def award_achievement():
    try:
        achievement_id = int(request.form.get("achievement_id", ""))
        student_profile_id = int(request.form.get("student_profile_id", ""))
    except (TypeError, ValueError):
        abort(400)

    achievement = Achievement.query.filter_by(
        id=achievement_id,
        institution_id=current_user.institution_id,
    ).first_or_404()

    student = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            StudentProfile.id == student_profile_id,
            User.institution_id == current_user.institution_id,
        )
        .first_or_404()
    )

    existing = StudentAchievement.query.filter_by(
        achievement_id=achievement.id,
        student_profile_id=student.id,
    ).first()

    if existing:
        flash("This student already has this achievement.", "warning")
        return redirect(url_for("admin.achievements_management"))

    award = StudentAchievement(
        achievement_id=achievement.id,
        student_profile_id=student.id,
        awarded_by_user_id=current_user.id,
        note=request.form.get("note", "").strip()[:500] or None,
    )
    db.session.add(award)
    db.session.commit()

    flash("Achievement awarded successfully.", "success")
    return redirect(url_for("admin.achievements_management"))


# ---------------------------------------------------------------------
# Institutional student management
# ---------------------------------------------------------------------

from app.models import (
    StudentProfile,
    StudentApplication,
    CampusEvent,
    EventRegistration,
    Achievement,
    StudentAchievement,
)


@admin_bp.get("/students")
@admin_required
def student_management():
    query = request.args.get("q", "").strip()
    department = request.args.get("department", "").strip()
    year = request.args.get("year", "").strip()

    records = (
        StudentProfile.query
        .join(User, StudentProfile.user_id == User.id)
        .filter(User.institution_id == current_user.institution_id)
    )

    if query:
        records = records.filter(
            db.or_(
                User.full_name.ilike(f"%{query}%"),
                User.email.ilike(f"%{query}%"),
                StudentProfile.register_number.ilike(f"%{query}%"),
            )
        )

    if department:
        records = records.filter(
            StudentProfile.department.ilike(f"%{department}%")
        )

    if year:
        try:
            records = records.filter(
                StudentProfile.graduation_year == int(year)
            )
        except ValueError:
            flash("Invalid graduation year filter.", "warning")

    students = records.order_by(User.full_name.asc()).limit(250).all()

    departments = [
        row[0] for row in (
            db.session.query(StudentProfile.department)
            .join(User, StudentProfile.user_id == User.id)
            .filter(
                User.institution_id == current_user.institution_id,
                StudentProfile.department.isnot(None),
            )
            .distinct()
            .order_by(StudentProfile.department)
            .all()
        )
    ]

    return render_template(
        "admin/students.html",
        students=students,
        query=query,
        selected_department=department,
        selected_year=year,
        departments=departments,
    )


# ---------------------------------------------------------------------
# Institutional company directory
# ---------------------------------------------------------------------

@admin_bp.get("/directory/companies")
@admin_required
def company_directory():
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()

    records = (
        CompanyProfile.query
        .join(User, CompanyProfile.user_id == User.id)
        .filter(User.institution_id == current_user.institution_id)
    )

    if query:
        records = records.filter(
            db.or_(
                User.full_name.ilike(f"%{query}%"),
                User.email.ilike(f"%{query}%"),
            )
        )

    if status in {"pending", "verified", "rejected"}:
        records = records.filter(
            CompanyProfile.verification_status == status
        )

    companies = records.order_by(User.full_name.asc()).limit(250).all()

    return render_template(
        "admin/company_directory.html",
        companies=companies,
        query=query,
        selected_status=status,
    )


# ---------------------------------------------------------------------
# Placement analytics
# ---------------------------------------------------------------------

@admin_bp.get("/analytics")
@admin_required
def analytics():
    institution_id = current_user.institution_id

    student_count = (
        db.session.query(func.count(StudentProfile.id))
        .join(User, StudentProfile.user_id == User.id)
        .filter(User.institution_id == institution_id)
        .scalar() or 0
    )

    company_counts = {}
    for status in ("pending", "verified", "rejected"):
        company_counts[status] = (
            db.session.query(func.count(CompanyProfile.id))
            .join(User, CompanyProfile.user_id == User.id)
            .filter(
                User.institution_id == institution_id,
                CompanyProfile.verification_status == status,
            )
            .scalar() or 0
        )

    opportunity_counts = {}
    for status in ("pending", "approved", "rejected"):
        opportunity_counts[status] = (
            db.session.query(func.count(RecruitmentOpportunity.id))
            .join(
                CompanyProfile,
                RecruitmentOpportunity.company_profile_id == CompanyProfile.id,
            )
            .join(User, CompanyProfile.user_id == User.id)
            .filter(
                User.institution_id == institution_id,
                RecruitmentOpportunity.status == status,
            )
            .scalar() or 0
        )

    application_counts = {}
    for status in (
        "submitted", "under_review", "shortlisted",
        "rejected", "selected", "withdrawn",
    ):
        application_counts[status] = (
            db.session.query(func.count(StudentApplication.id))
            .join(
                StudentProfile,
                StudentApplication.student_profile_id == StudentProfile.id,
            )
            .join(User, StudentProfile.user_id == User.id)
            .filter(
                User.institution_id == institution_id,
                StudentApplication.status == status,
            )
            .scalar() or 0
        )

    event_count = (
        CampusEvent.query
        .filter_by(institution_id=institution_id)
        .count()
    )

    published_event_count = (
        CampusEvent.query
        .filter_by(institution_id=institution_id, status="published")
        .count()
    )

    registration_count = (
        db.session.query(func.count(EventRegistration.id))
        .join(CampusEvent, EventRegistration.event_id == CampusEvent.id)
        .filter(
            CampusEvent.institution_id == institution_id,
            EventRegistration.status == "registered",
        )
        .scalar() or 0
    )

    achievement_count = (
        db.session.query(func.count(StudentAchievement.id))
        .join(
            Achievement,
            StudentAchievement.achievement_id == Achievement.id,
        )
        .filter(Achievement.institution_id == institution_id)
        .scalar() or 0
    )

    return render_template(
        "admin/analytics.html",
        student_count=student_count,
        company_counts=company_counts,
        opportunity_counts=opportunity_counts,
        application_counts=application_counts,
        event_count=event_count,
        published_event_count=published_event_count,
        registration_count=registration_count,
        achievement_count=achievement_count,
    )


# Event attendance and feedback administration
@admin_bp.get("/events/<int:event_id>/attendees")
@admin_required
def event_attendees(event_id):
    from app.models import CampusEvent, EventRegistration

    event = CampusEvent.query.filter_by(
        id=event_id,
        institution_id=current_user.institution_id,
    ).first_or_404()

    registrations = (
        EventRegistration.query
        .filter_by(event_id=event.id)
        .order_by(EventRegistration.registered_at.asc())
        .all()
    )

    return render_template(
        "admin/event_attendees.html",
        event=event,
        registrations=registrations,
    )


@admin_bp.post("/events/<int:event_id>/attendees/<int:registration_id>/attendance")
@admin_required
def update_event_attendance(event_id, registration_id):
    from flask import abort
    from app.models import CampusEvent, EventRegistration

    event = CampusEvent.query.filter_by(
        id=event_id,
        institution_id=current_user.institution_id,
    ).first_or_404()

    registration = EventRegistration.query.filter_by(
        id=registration_id,
        event_id=event.id,
    ).first_or_404()

    new_status = request.form.get("attendance_status", "").strip()

    if new_status not in {"attended", "no_show", "registered"}:
        abort(400)

    if new_status == "attended":
        registration.status = "attended"
        registration.attended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        registration.checked_in_by_user_id = current_user.id
    elif new_status == "no_show":
        registration.status = "no_show"
        registration.attended_at = None
        registration.checked_in_by_user_id = current_user.id
    else:
        registration.status = "registered"
        registration.attended_at = None
        registration.checked_in_by_user_id = None

    db.session.commit()
    flash("Attendance record updated.", "success")
    return redirect(url_for("admin.event_attendees", event_id=event.id))



# ---------------------------------------------------------
# Skill evidence verification
# ---------------------------------------------------------

@admin_bp.get("/skills")
@admin_required
def skill_reviews():
    from app.models import StudentSkill, StudentProfile, User

    skills = (
        StudentSkill.query
        .join(StudentProfile, StudentSkill.student_profile_id == StudentProfile.id)
        .join(User, StudentProfile.user_id == User.id)
        .filter(User.institution_id == current_user.institution_id)
        .order_by(StudentSkill.created_at.desc())
        .all()
    )

    return render_template("admin/skill_reviews.html", skills=skills)


@admin_bp.post("/skills/<int:skill_id>/review")
@admin_required
def review_student_skill(skill_id):
    from datetime import datetime
    from app.models import StudentSkill, StudentProfile, User

    skill = (
        StudentSkill.query
        .join(StudentProfile, StudentSkill.student_profile_id == StudentProfile.id)
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            StudentSkill.id == skill_id,
            User.institution_id == current_user.institution_id,
        )
        .first_or_404()
    )

    decision = request.form.get("decision", "").strip()
    note = request.form.get("verification_note", "").strip()

    if decision not in {"verified", "rejected", "pending"}:
        abort(400)

    if len(note) > 500:
        flash("Review note must not exceed 500 characters.", "danger")
        return redirect(url_for("admin.skill_reviews"))

    skill.verification_status = decision
    skill.verification_note = note or None

    if decision == "verified":
        skill.verified_by_user_id = current_user.id
        skill.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        skill.verified_by_user_id = None
        skill.verified_at = None

    db.session.commit()
    flash("Skill evidence review saved.", "success")
    return redirect(url_for("admin.skill_reviews"))



# =========================================================
# Technical Assessment Administration
# =========================================================

@admin_bp.route("/assessments", methods=["GET", "POST"])
@admin_required
def assessment_management():
    from app.models import TechnicalAssessment

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "General").strip()
        difficulty = request.form.get("difficulty", "intermediate").strip()
        instructions = request.form.get("instructions", "").strip()

        try:
            duration = int(request.form.get("duration_minutes", "30"))
            pass_percentage = float(request.form.get("pass_percentage", "50"))
            max_attempts = int(request.form.get("max_attempts", "1"))
        except (ValueError, TypeError):
            flash("Enter valid assessment settings.", "danger")
            return redirect(url_for("admin.assessment_management"))

        if not title or len(title) > 180 or not description:
            flash("Title and description are required.", "danger")
        elif duration < 1 or duration > 300:
            flash("Duration must be between 1 and 300 minutes.", "danger")
        elif not 0 <= pass_percentage <= 100:
            flash("Pass percentage must be between 0 and 100.", "danger")
        elif not 1 <= max_attempts <= 10:
            flash("Maximum attempts must be between 1 and 10.", "danger")
        elif difficulty not in {"beginner", "intermediate", "advanced"}:
            flash("Choose a valid difficulty.", "danger")
        else:
            assessment = TechnicalAssessment(
                institution_id=current_user.institution_id,
                created_by_user_id=current_user.id,
                title=title,
                description=description,
                category=category[:80],
                difficulty=difficulty,
                instructions=instructions,
                duration_minutes=duration,
                pass_percentage=pass_percentage,
                max_attempts=max_attempts,
                randomize_questions=request.form.get("randomize_questions") == "on",
                status="draft",
            )
            db.session.add(assessment)
            db.session.commit()
            flash("Assessment created. Add questions before publishing.", "success")
            return redirect(url_for(
                "admin.assessment_questions", assessment_id=assessment.id
            ))

    assessments = (
        TechnicalAssessment.query
        .filter_by(institution_id=current_user.institution_id)
        .order_by(TechnicalAssessment.created_at.desc()).all()
    )
    return render_template("admin/assessments.html", assessments=assessments)


@admin_bp.route("/assessments/<int:assessment_id>/questions", methods=["GET", "POST"])
@admin_required
def assessment_questions(assessment_id):
    import json
    from app.models import TechnicalAssessment, AssessmentQuestion

    assessment = TechnicalAssessment.query.filter_by(
        id=assessment_id,
        institution_id=current_user.institution_id,
    ).first_or_404()

    if assessment.status != "draft":
        flash("Only draft assessments can be edited.", "warning")
        return redirect(url_for("admin.assessment_management"))

    if request.method == "POST":
        question_text = request.form.get("question_text", "").strip()
        question_type = request.form.get("question_type", "mcq")
        explanation = request.form.get("explanation", "").strip()

        try:
            marks = float(request.form.get("marks", "1"))
        except (ValueError, TypeError):
            marks = 0

        options = None
        correct_answer = None

        if question_type == "mcq":
            choices = [
                request.form.get("option_a", "").strip(),
                request.form.get("option_b", "").strip(),
                request.form.get("option_c", "").strip(),
                request.form.get("option_d", "").strip(),
            ]
            correct_answer = request.form.get("correct_answer", "").strip().upper()
            if not all(choices) or correct_answer not in {"A", "B", "C", "D"}:
                flash("Provide all four options and select the correct answer.", "danger")
                return redirect(url_for(
                    "admin.assessment_questions", assessment_id=assessment.id
                ))
            options = json.dumps(dict(zip(["A", "B", "C", "D"], choices)))
        elif question_type != "descriptive":
            flash("Invalid question type.", "danger")
            return redirect(url_for(
                "admin.assessment_questions", assessment_id=assessment.id
            ))

        if not question_text or len(question_text) > 10000 or not 0 < marks <= 100:
            flash("Enter a valid question and marks greater than zero.", "danger")
        elif len(explanation) > 5000:
            flash("Explanation is too long.", "danger")
        else:
            question = AssessmentQuestion(
                assessment_id=assessment.id,
                question_text=question_text,
                question_type=question_type,
                options_json=options,
                correct_answer=correct_answer,
                explanation=explanation or None,
                marks=marks,
                position=len(assessment.questions) + 1,
            )
            db.session.add(question)
            db.session.commit()
            flash("Question added.", "success")

        return redirect(url_for(
            "admin.assessment_questions", assessment_id=assessment.id
        ))

    return render_template(
        "admin/assessment_questions.html",
        assessment=assessment,
    )


@admin_bp.post("/assessments/<int:assessment_id>/publish")
@admin_required
def publish_assessment(assessment_id):
    from datetime import datetime
    from app.models import TechnicalAssessment

    assessment = TechnicalAssessment.query.filter_by(
        id=assessment_id,
        institution_id=current_user.institution_id,
    ).first_or_404()

    if assessment.status != "draft":
        flash("Only draft assessments can be published.", "warning")
    elif not assessment.questions:
        flash("Add at least one question before publishing.", "danger")
    elif any(
        q.question_type == "mcq" and not q.correct_answer
        for q in assessment.questions
    ):
        flash("Every MCQ must have a correct answer.", "danger")
    else:
        assessment.status = "published"
        assessment.published_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()
        flash("Assessment published and available to students.", "success")

    return redirect(url_for("admin.assessment_management"))


@admin_bp.get("/assessment-attempts")
@admin_required
def assessment_attempts():
    from app.models import AssessmentAttempt, TechnicalAssessment, StudentProfile, User

    attempts = (
        AssessmentAttempt.query
        .join(TechnicalAssessment)
        .join(StudentProfile, AssessmentAttempt.student_profile_id == StudentProfile.id)
        .join(User, StudentProfile.user_id == User.id)
        .filter(
            TechnicalAssessment.institution_id == current_user.institution_id
        )
        .order_by(AssessmentAttempt.started_at.desc())
        .all()
    )
    return render_template("admin/assessment_attempts.html", attempts=attempts)


@admin_bp.route("/assessment-attempts/<int:attempt_id>/grade", methods=["GET", "POST"])
@admin_required
def grade_assessment_attempt(attempt_id):
    from datetime import datetime
    from app.models import AssessmentAttempt, TechnicalAssessment, AssessmentAnswer

    attempt = (
        AssessmentAttempt.query
        .join(TechnicalAssessment)
        .filter(
            AssessmentAttempt.id == attempt_id,
            TechnicalAssessment.institution_id == current_user.institution_id,
        ).first_or_404()
    )

    if attempt.status not in {"manual_review", "graded"}:
        flash("This attempt is not ready for manual grading.", "warning")
        return redirect(url_for("admin.assessment_attempts"))

    descriptive = [
        answer for answer in attempt.answers
        if answer.question.question_type == "descriptive"
    ]

    if request.method == "POST":
        for answer in descriptive:
            raw = request.form.get(f"marks_{answer.id}", "")
            feedback = request.form.get(f"feedback_{answer.id}", "").strip()
            try:
                awarded = float(raw)
            except (ValueError, TypeError):
                flash("Enter valid marks for every descriptive answer.", "danger")
                return redirect(url_for(
                    "admin.grade_assessment_attempt", attempt_id=attempt.id
                ))

            if awarded < 0 or awarded > answer.question.marks:
                flash("Awarded marks must be within the question's maximum marks.", "danger")
                return redirect(url_for(
                    "admin.grade_assessment_attempt", attempt_id=attempt.id
                ))

            answer.marks_awarded = awarded
            answer.reviewer_feedback = feedback[:3000] or None
            answer.evaluated_by_user_id = current_user.id
            answer.evaluated_at = datetime.now(timezone.utc).replace(tzinfo=None)

        if all(a.marks_awarded is not None for a in attempt.answers):
            attempt.score = sum(a.marks_awarded or 0 for a in attempt.answers)
            attempt.total_marks = sum(a.question.marks for a in attempt.answers)
            percentage = (
                attempt.score / attempt.total_marks * 100
                if attempt.total_marks else 0
            )
            attempt.passed = percentage >= attempt.assessment.pass_percentage
            attempt.status = "graded"
            attempt.graded_by_user_id = current_user.id
            attempt.graded_at = datetime.now(timezone.utc).replace(tzinfo=None)
        else:
            attempt.status = "manual_review"

        db.session.commit()
        flash("Assessment grading saved.", "success")
        return redirect(url_for("admin.assessment_attempts"))

    return render_template(
        "admin/grade_assessment.html",
        attempt=attempt,
        descriptive=descriptive,
    )



# ============================================================
# GRADIENT: ADMIN RECRUITMENT MONITORING
# ============================================================

@admin_bp.route("/recruitment-monitor")
@admin_required
def recruitment_monitor():
    from flask import render_template_string
    from flask_login import current_user
    from app.models import (
        RecruitmentRound, RecruitmentOpportunity, CompanyProfile,
        ApplicationRoundResult, StudentApplication,
    )

    rounds = (
        RecruitmentRound.query
        .join(RecruitmentOpportunity)
        .join(CompanyProfile)
        .filter(
            CompanyProfile.user_id.isnot(None),
            RecruitmentOpportunity.company_profile_id == CompanyProfile.id,
        )
        .order_by(RecruitmentRound.created_at.desc())
        .all()
    )

    # Keep only opportunities belonging to the administrator's institution.
    rounds = [
        item for item in rounds
        if item.opportunity
        and item.opportunity.company_profile
        and item.opportunity.company_profile.user
        and item.opportunity.company_profile.user.institution_id
            == current_user.institution_id
    ]

    rows = []
    for recruitment_round in rounds:
        results = ApplicationRoundResult.query.filter_by(
            round_id=recruitment_round.id
        ).all()

        rows.append({
            "round": recruitment_round,
            "opportunity": recruitment_round.opportunity,
            "total": len(results),
            "passed": sum(r.decision == "passed" for r in results),
            "failed": sum(r.decision == "failed" for r in results),
            "pending": sum(r.decision == "pending" for r in results),
        })

    page = """
    <!doctype html>
    <html lang="en">
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <title>Recruitment Monitor | GRADIENT</title>
      <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css"
            rel="stylesheet">
    </head>
    <body class="bg-light">
    <main class="container py-4">
      <h2 class="fw-bold">Recruitment monitoring</h2>
      <p class="text-muted">Monitor recruitment rounds across your institution.</p>

      <div class="card border-0 shadow-sm">
        <div class="table-responsive">
          <table class="table align-middle mb-0">
            <thead>
              <tr>
                <th>Opportunity</th>
                <th>Round</th>
                <th>Stage</th>
                <th>Candidates</th>
                <th>Passed</th>
                <th>Failed</th>
                <th>Pending</th>
              </tr>
            </thead>
            <tbody>
            {% for row in rows %}
              <tr>
                <td>{{ row.opportunity.title }}</td>
                <td>{{ row.round.title }}</td>
                <td>{{ row.round.sequence }}</td>
                <td>{{ row.total }}</td>
                <td><span class="badge text-bg-success">{{ row.passed }}</span></td>
                <td><span class="badge text-bg-danger">{{ row.failed }}</span></td>
                <td><span class="badge text-bg-secondary">{{ row.pending }}</span></td>
              </tr>
            {% else %}
              <tr><td colspan="7" class="text-center py-4 text-muted">
                No recruitment rounds found.
              </td></tr>
            {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
    </main>
    </body>
    </html>
    """

    return render_template_string(page, rows=rows)


# ============================================================
