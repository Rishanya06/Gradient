from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager


def utc_now():
    return datetime.now(timezone.utc)


class Institution(db.Model):
    __tablename__ = "institutions"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    code = db.Column(db.String(30), unique=True, nullable=False)
    email_domain = db.Column(db.String(120))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now)

    users = db.relationship("User", back_populates="institution")


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    institution_id = db.Column(
        db.Integer, db.ForeignKey("institutions.id"), nullable=True
    )
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    account_status = db.Column(
        db.String(20), default="active", nullable=False
    )
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now)

    institution = db.relationship("Institution", back_populates="users")
    student_profile = db.relationship(
        "StudentProfile", back_populates="user", uselist=False
    )
    company_profile = db.relationship(
        "CompanyProfile", back_populates="user", uselist=False
    )
    admin_profile = db.relationship(
        "AdminProfile", back_populates="user", uselist=False
    )

    @property
    def is_active(self):
        return self.account_status == "active"

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class StudentProfile(db.Model):
    __tablename__ = "student_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    register_number = db.Column(db.String(40), unique=True)
    department = db.Column(db.String(120))
    programme = db.Column(db.String(100))
    academic_year = db.Column(db.String(30))
    graduation_year = db.Column(db.Integer)
    cgpa = db.Column(db.Float)
    active_backlogs = db.Column(db.Integer, default=0)
    profile_completion = db.Column(db.Integer, default=0)

    # Private saved resume for reuse in future applications.
    saved_resume_storage_name = db.Column(db.String(255))
    saved_resume_original_filename = db.Column(db.String(255))
    saved_resume_size_bytes = db.Column(db.Integer)

    user = db.relationship("User", back_populates="student_profile")


class CompanyProfile(db.Model):
    __tablename__ = "company_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    company_name = db.Column(db.String(180), nullable=False)
    website = db.Column(db.String(255))
    industry = db.Column(db.String(120))
    description = db.Column(db.Text)
    verification_status = db.Column(
        db.String(20), default="pending", nullable=False
    )

    user = db.relationship("User", back_populates="company_profile")


class AdminProfile(db.Model):
    __tablename__ = "admin_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    designation = db.Column(db.String(120))

    user = db.relationship("User", back_populates="admin_profile")

class StudentProfileDetails(db.Model):
    __tablename__ = "student_profile_details"

    id = db.Column(db.Integer, primary_key=True)
    student_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profiles.id"),
        unique=True,
        nullable=False
    )

    bio = db.Column(db.Text)
    technical_skills = db.Column(db.Text)
    soft_skills = db.Column(db.Text)
    interests = db.Column(db.Text)
    career_interests = db.Column(db.Text)
    preferred_work_mode = db.Column(db.String(30), default="Any")

    github_url = db.Column(db.String(255))
    linkedin_url = db.Column(db.String(255))
    portfolio_url = db.Column(db.String(255))

    student_profile = db.relationship(
        "StudentProfile",
        backref=db.backref("details", uselist=False)
    )


class StudentProject(db.Model):
    __tablename__ = "student_projects"

    id = db.Column(db.Integer, primary_key=True)
    student_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profiles.id"),
        nullable=False,
        index=True
    )

    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text)
    technologies = db.Column(db.String(500))
    project_url = db.Column(db.String(255))
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now)

    student_profile = db.relationship(
        "StudentProfile",
        backref=db.backref(
            "projects",
            lazy=True,
            cascade="all, delete-orphan"
        )
    )


class StudentExperience(db.Model):
    __tablename__ = "student_experiences"

    id = db.Column(db.Integer, primary_key=True)
    student_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profiles.id"),
        nullable=False,
        index=True
    )

    role = db.Column(db.String(180), nullable=False)
    organization = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text)
    employment_type = db.Column(db.String(50))
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    currently_working = db.Column(db.Boolean, default=False)

    student_profile = db.relationship(
        "StudentProfile",
        backref=db.backref(
            "experiences",
            lazy=True,
            cascade="all, delete-orphan"
        )
    )

class RecruitmentOpportunity(db.Model):
    __tablename__ = "recruitment_opportunities"

    id = db.Column(db.Integer, primary_key=True)

    company_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("company_profiles.id"),
        nullable=False,
        index=True,
    )

    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False)
    role_type = db.Column(db.String(50), nullable=False)
    location = db.Column(db.String(180))
    work_mode = db.Column(db.String(30), nullable=False, default="onsite")
    compensation = db.Column(db.String(120))
    application_deadline = db.Column(db.Date, nullable=False)

    # Comma-separated values, parsed and validated by the application.
    eligible_departments = db.Column(db.Text)
    eligible_graduation_years = db.Column(db.Text)

    min_cgpa = db.Column(db.Float, nullable=False, default=0.0)
    max_active_backlogs = db.Column(db.Integer, nullable=False, default=0)

    required_skills = db.Column(db.Text)
    preferred_skills = db.Column(db.Text)

    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
        index=True,
    )

    rejection_reason = db.Column(db.Text)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(db.DateTime(timezone=True))

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    company = db.relationship(
        "CompanyProfile",
        backref=db.backref("opportunities", lazy=True),
    )

    reviewer = db.relationship(
        "User",
        foreign_keys=[reviewed_by],
    )

    def __repr__(self):
        return (
            f"<RecruitmentOpportunity {self.id}: "
            f"{self.title} ({self.status})>"
        )

@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


class StudentApplication(db.Model):
    __tablename__ = "student_applications"

    id = db.Column(db.Integer, primary_key=True)

    student_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profiles.id"),
        nullable=False,
        index=True,
    )

    opportunity_id = db.Column(
        db.Integer,
        db.ForeignKey("recruitment_opportunities.id"),
        nullable=False,
        index=True,
    )

    cover_letter = db.Column(db.Text)

    # Immutable resume snapshot for this application.
    resume_storage_name = db.Column(db.String(255))
    resume_original_filename = db.Column(db.String(255))
    resume_size_bytes = db.Column(db.Integer)
    status = db.Column(
        db.String(30),
        nullable=False,
        default="submitted",
        index=True,
    )

    recruiter_notes = db.Column(db.Text)

    submitted_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "student_profile_id",
            "opportunity_id",
            name="uq_student_opportunity_application",
        ),
    )

    student = db.relationship(
        "StudentProfile",
        backref=db.backref("applications", lazy=True),
    )

    opportunity = db.relationship(
        "RecruitmentOpportunity",
        backref=db.backref("applications", lazy=True),
    )


# ---------------------------------------------------------------------
# Interview scheduling and in-app notifications
# ---------------------------------------------------------------------

from datetime import datetime


class InterviewSchedule(db.Model):
    __tablename__ = "interview_schedules"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("student_applications.id"),
        nullable=False,
        index=True,
    )
    scheduled_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
    )
    title = db.Column(db.String(180), nullable=False, default="Interview")
    scheduled_at = db.Column(db.DateTime, nullable=False, index=True)
    duration_minutes = db.Column(db.Integer, nullable=False, default=30)
    mode = db.Column(db.String(20), nullable=False, default="online")
    meeting_details = db.Column(db.String(1000))
    instructions = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default="scheduled", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )

    application = db.relationship(
        "StudentApplication",
        backref=db.backref("interviews", lazy=True),
    )
    scheduler = db.relationship("User", foreign_keys=[scheduled_by_user_id])


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(180), nullable=False)
    message = db.Column(db.String(1000), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="general")
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    user = db.relationship(
        "User",
        backref=db.backref("notifications", lazy=True),
    )


# ---------------------------------------------------------------------
# Campus events and student achievements
# ---------------------------------------------------------------------

class CampusEvent(db.Model):
    __tablename__ = "campus_events"

    id = db.Column(db.Integer, primary_key=True)
    institution_id = db.Column(
        db.Integer, db.ForeignKey("institutions.id"),
        nullable=False, index=True
    )
    created_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), nullable=False, default="general")
    location = db.Column(db.String(180))
    starts_at = db.Column(db.DateTime, nullable=False, index=True)
    ends_at = db.Column(db.DateTime, nullable=False)
    registration_deadline = db.Column(db.DateTime, nullable=False)
    capacity = db.Column(db.Integer)
    status = db.Column(db.String(20), nullable=False, default="draft", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = db.Column(
        db.DateTime, nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    creator = db.relationship("User", foreign_keys=[created_by_user_id])


class EventRegistration(db.Model):
    __tablename__ = "event_registrations"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("campus_events.id"),
        nullable=False, index=True
    )
    student_profile_id = db.Column(
        db.Integer, db.ForeignKey("student_profiles.id"),
        nullable=False, index=True
    )
    status = db.Column(db.String(20), nullable=False, default="registered")
    registered_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    attended_at = db.Column(db.DateTime)
    checked_in_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=True
    )
    feedback_rating = db.Column(db.Integer)
    feedback_comment = db.Column(db.Text)
    feedback_submitted_at = db.Column(db.DateTime)

    __table_args__ = (
        db.UniqueConstraint(
            "event_id", "student_profile_id",
            name="uq_event_student_registration"
        ),
    )

    event = db.relationship(
        "CampusEvent",
        backref=db.backref("registrations", lazy=True)
    )
    student = db.relationship("StudentProfile")


class Achievement(db.Model):
    __tablename__ = "achievements"

    id = db.Column(db.Integer, primary_key=True)
    institution_id = db.Column(
        db.Integer, db.ForeignKey("institutions.id"),
        nullable=False, index=True
    )
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    badge_icon = db.Column(db.String(60), nullable=False, default="🏆")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class StudentAchievement(db.Model):
    __tablename__ = "student_achievements"

    id = db.Column(db.Integer, primary_key=True)
    achievement_id = db.Column(
        db.Integer, db.ForeignKey("achievements.id"),
        nullable=False, index=True
    )
    student_profile_id = db.Column(
        db.Integer, db.ForeignKey("student_profiles.id"),
        nullable=False, index=True
    )
    awarded_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    awarded_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    note = db.Column(db.String(500))
    verification_code = db.Column(
        db.String(36), unique=True,
        nullable=True,
        default=lambda: str(__import__("uuid").uuid4())
    )

    __table_args__ = (
        db.UniqueConstraint(
            "achievement_id", "student_profile_id",
            name="uq_student_achievement"
        ),
    )

    achievement = db.relationship("Achievement")
    student = db.relationship("StudentProfile")
    awarded_by = db.relationship("User", foreign_keys=[awarded_by_user_id])


class StudentSkill(db.Model):
    __tablename__ = "student_skills"

    id = db.Column(db.Integer, primary_key=True)
    student_profile_id = db.Column(
        db.Integer, db.ForeignKey("student_profiles.id"),
        nullable=False, index=True
    )
    skill_name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="technical")
    proficiency = db.Column(db.String(30), nullable=False)
    years_experience = db.Column(db.Float, nullable=False, default=0)
    description = db.Column(db.String(1000))
    evidence_url = db.Column(db.String(500))
    evidence_type = db.Column(db.String(40), default="portfolio")
    verification_status = db.Column(
        db.String(20), nullable=False, default="pending", index=True
    )
    verification_note = db.Column(db.String(500))
    verified_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id")
    )
    verified_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = db.Column(
        db.DateTime, nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    student = db.relationship("StudentProfile")
    verifier = db.relationship("User", foreign_keys=[verified_by_user_id])




# =========================================================
# GRADIENT TECHNICAL ASSESSMENT ENGINE
# =========================================================

class TechnicalAssessment(db.Model):
    __tablename__ = "technical_assessments"

    id = db.Column(db.Integer, primary_key=True)
    institution_id = db.Column(
        db.Integer, db.ForeignKey("institutions.id"),
        nullable=False, index=True
    )
    created_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(80), nullable=False, default="General")
    difficulty = db.Column(db.String(20), nullable=False, default="intermediate")
    instructions = db.Column(db.Text)
    duration_minutes = db.Column(db.Integer, nullable=False, default=30)
    pass_percentage = db.Column(db.Float, nullable=False, default=50)
    max_attempts = db.Column(db.Integer, nullable=False, default=1)
    randomize_questions = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(20), nullable=False, default="draft", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    published_at = db.Column(db.DateTime)

    creator = db.relationship("User", foreign_keys=[created_by_user_id])
    questions = db.relationship(
        "AssessmentQuestion", back_populates="assessment",
        cascade="all, delete-orphan", order_by="AssessmentQuestion.position"
    )


class AssessmentQuestion(db.Model):
    __tablename__ = "assessment_questions"

    id = db.Column(db.Integer, primary_key=True)
    assessment_id = db.Column(
        db.Integer, db.ForeignKey("technical_assessments.id"),
        nullable=False, index=True
    )
    question_text = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(20), nullable=False, default="mcq")
    options_json = db.Column(db.Text)
    correct_answer = db.Column(db.Text)
    explanation = db.Column(db.Text)
    marks = db.Column(db.Float, nullable=False, default=1)
    position = db.Column(db.Integer, nullable=False, default=1)

    assessment = db.relationship("TechnicalAssessment", back_populates="questions")


class AssessmentAttempt(db.Model):
    __tablename__ = "assessment_attempts"

    id = db.Column(db.Integer, primary_key=True)
    assessment_id = db.Column(
        db.Integer, db.ForeignKey("technical_assessments.id"),
        nullable=False, index=True
    )
    student_profile_id = db.Column(
        db.Integer, db.ForeignKey("student_profiles.id"),
        nullable=False, index=True
    )
    attempt_number = db.Column(db.Integer, nullable=False)
    question_order_json = db.Column(db.Text, nullable=False)
    started_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    deadline_at = db.Column(db.DateTime, nullable=False)
    submitted_at = db.Column(db.DateTime)
    status = db.Column(db.String(25), nullable=False, default="in_progress", index=True)
    score = db.Column(db.Float)
    total_marks = db.Column(db.Float, nullable=False, default=0)
    passed = db.Column(db.Boolean)
    graded_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    graded_at = db.Column(db.DateTime)
    verification_code = db.Column(db.String(36), unique=True, nullable=False)

    assessment = db.relationship("TechnicalAssessment")
    student = db.relationship("StudentProfile")
    grader = db.relationship("User", foreign_keys=[graded_by_user_id])
    answers = db.relationship(
        "AssessmentAnswer", back_populates="attempt",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint(
            "assessment_id", "student_profile_id", "attempt_number",
            name="uq_assessment_student_attempt"
        ),
    )


class AssessmentAnswer(db.Model):
    __tablename__ = "assessment_answers"

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(
        db.Integer, db.ForeignKey("assessment_attempts.id"),
        nullable=False, index=True
    )
    question_id = db.Column(
        db.Integer, db.ForeignKey("assessment_questions.id"),
        nullable=False
    )
    answer_text = db.Column(db.Text)
    marks_awarded = db.Column(db.Float)
    reviewer_feedback = db.Column(db.Text)
    evaluated_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    evaluated_at = db.Column(db.DateTime)

    attempt = db.relationship("AssessmentAttempt", back_populates="answers")
    question = db.relationship("AssessmentQuestion")

    __table_args__ = (
        db.UniqueConstraint(
            "attempt_id", "question_id",
            name="uq_assessment_attempt_question"
        ),
    )


# ============================================================
# RECRUITMENT ROUNDS AND CANDIDATE PROGRESSION
# ============================================================

class RecruitmentRound(db.Model):
    __tablename__ = "recruitment_rounds"

    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(
        db.Integer,
        db.ForeignKey("recruitment_opportunities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text)
    round_type = db.Column(db.String(40), nullable=False, default="other")
    position = db.Column(db.Integer, nullable=False)
    scheduled_at = db.Column(db.DateTime)
    duration_minutes = db.Column(db.Integer, default=60, nullable=False)
    status = db.Column(db.String(20), default="draft", nullable=False, index=True)
    created_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "opportunity_id", "position",
            name="uq_recruitment_round_opportunity_position",
        ),
        db.CheckConstraint("position >= 1", name="ck_recruitment_round_position"),
        db.CheckConstraint(
            "duration_minutes >= 1",
            name="ck_recruitment_round_duration",
        ),
    )

    opportunity = db.relationship(
        "RecruitmentOpportunity",
        backref=db.backref("recruitment_rounds", lazy="dynamic",
                           cascade="all, delete-orphan"),
    )
    evaluations = db.relationship(
        "CandidateRoundEvaluation",
        back_populates="recruitment_round",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )


class CandidateRoundEvaluation(db.Model):
    __tablename__ = "candidate_round_evaluations"

    id = db.Column(db.Integer, primary_key=True)
    recruitment_round_id = db.Column(
        db.Integer,
        db.ForeignKey("recruitment_rounds.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("student_applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    decision = db.Column(
        db.String(25), nullable=False, default="pending", index=True
    )
    score = db.Column(db.Float)
    maximum_score = db.Column(db.Float)
    feedback = db.Column(db.Text)
    evaluated_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    evaluated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "recruitment_round_id",
            "application_id",
            name="uq_candidate_round_application",
        ),
        db.CheckConstraint(
            "score IS NULL OR score >= 0",
            name="ck_candidate_round_score_nonnegative",
        ),
        db.CheckConstraint(
            "maximum_score IS NULL OR maximum_score > 0",
            name="ck_candidate_round_maximum_positive",
        ),
    )

    recruitment_round = db.relationship(
        "RecruitmentRound", back_populates="evaluations"
    )
    application = db.relationship("StudentApplication")
    evaluator = db.relationship("User", foreign_keys=[evaluated_by_user_id])


# ============================================================
# GRADIENT: MULTI-STAGE RECRUITMENT AND AUDIT TRAIL
# ============================================================



class ApplicationRoundResult(db.Model):
    __tablename__ = "application_round_results"

    id = db.Column(db.Integer, primary_key=True)
    round_id = db.Column(
        db.Integer,
        db.ForeignKey("recruitment_rounds.id"),
        nullable=False,
        index=True,
    )
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("student_applications.id"),
        nullable=False,
        index=True,
    )
    decision = db.Column(
        db.String(20), nullable=False, default="pending"
    )
    score = db.Column(db.Float)
    feedback = db.Column(db.Text)
    evaluated_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id")
    )
    evaluated_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    __table_args__ = (
        db.UniqueConstraint(
            "round_id", "application_id",
            name="uq_application_recruitment_round",
        ),
    )


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    institution_id = db.Column(
        db.Integer, db.ForeignKey("institutions.id"),
        nullable=False, index=True,
    )
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"),
        nullable=False, index=True,
    )
    action = db.Column(db.String(100), nullable=False)
    entity_type = db.Column(db.String(80), nullable=False)
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
