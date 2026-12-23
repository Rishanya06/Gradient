"""Resource-level tenant isolation for GRADIENT recruiter routes."""

from flask import abort, request
from flask_login import current_user

from app.extensions import db
from app.models import (
    User,
    StudentProfile,
    CompanyProfile,
    RecruitmentOpportunity,
    StudentApplication,
    RecruitmentRound,
    InterviewSchedule,
)


def register_company_tenant_guard(blueprint):
    """Register ownership checks without global ORM query interception."""

    if getattr(blueprint, "_gradient_tenant_guard_installed", False):
        return

    @blueprint.before_app_request
    def gradient_company_resource_guard():
        endpoint = request.endpoint or ""

        if not endpoint.startswith("company."):
            return None

        if not current_user.is_authenticated:
            return None

        if current_user.role != "company":
            abort(403)

        institution_id = current_user.institution_id
        company = current_user.company_profile

        if institution_id is None or company is None:
            abort(403)

        company_id = company.id
        args = request.view_args or {}

        def student_belongs_here(profile_id):
            return (
                db.session.query(StudentProfile.id)
                .join(User, StudentProfile.user_id == User.id)
                .filter(
                    StudentProfile.id == profile_id,
                    User.institution_id == institution_id,
                    User.role == "student",
                    User.account_status == "active",
                )
                .first()
                is not None
            )

        def opportunity_belongs_here(opportunity_id):
            return (
                db.session.query(RecruitmentOpportunity.id)
                .filter(
                    RecruitmentOpportunity.id == opportunity_id,
                    RecruitmentOpportunity.company_profile_id == company_id,
                )
                .first()
                is not None
            )

        def application_belongs_here(application_id):
            return (
                db.session.query(StudentApplication.id)
                .join(
                    RecruitmentOpportunity,
                    StudentApplication.opportunity_id
                    == RecruitmentOpportunity.id,
                )
                .join(
                    StudentProfile,
                    StudentApplication.student_profile_id
                    == StudentProfile.id,
                )
                .join(User, StudentProfile.user_id == User.id)
                .filter(
                    StudentApplication.id == application_id,
                    RecruitmentOpportunity.company_profile_id == company_id,
                    User.institution_id == institution_id,
                    User.role == "student",
                    User.account_status == "active",
                )
                .first()
                is not None
            )

        def round_belongs_here(round_id):
            return (
                db.session.query(RecruitmentRound.id)
                .join(
                    RecruitmentOpportunity,
                    RecruitmentRound.opportunity_id
                    == RecruitmentOpportunity.id,
                )
                .filter(
                    RecruitmentRound.id == round_id,
                    RecruitmentOpportunity.company_profile_id == company_id,
                )
                .first()
                is not None
            )

        def interview_belongs_here(interview_id):
            return (
                db.session.query(InterviewSchedule.id)
                .join(
                    StudentApplication,
                    InterviewSchedule.application_id
                    == StudentApplication.id,
                )
                .join(
                    RecruitmentOpportunity,
                    StudentApplication.opportunity_id
                    == RecruitmentOpportunity.id,
                )
                .join(
                    StudentProfile,
                    StudentApplication.student_profile_id
                    == StudentProfile.id,
                )
                .join(User, StudentProfile.user_id == User.id)
                .filter(
                    InterviewSchedule.id == interview_id,
                    RecruitmentOpportunity.company_profile_id == company_id,
                    User.institution_id == institution_id,
                    User.role == "student",
                    User.account_status == "active",
                )
                .first()
                is not None
            )

        checks = (
            ("student_profile_id", student_belongs_here),
            ("opportunity_id", opportunity_belongs_here),
            ("application_id", application_belongs_here),
            ("round_id", round_belongs_here),
            ("interview_id", interview_belongs_here),
        )

        for argument, checker in checks:
            resource_id = args.get(argument)
            if resource_id is not None and not checker(resource_id):
                # Return 404 rather than disclosing another institution's
                # records or confirming that a record exists.
                abort(404)

        return None

    blueprint._gradient_tenant_guard_installed = True
