"""
GRADIENT multi-institution tenant isolation.

Recruiter requests are restricted to:
- Their institution's students.
- Their own company profile.
- Their own opportunities and recruitment records.

No database migrations or data deletion are performed.
"""

from flask import abort, has_request_context, request
from flask_login import current_user
from sqlalchemy import event, select, exists
from sqlalchemy.orm import Session, with_loader_criteria

from app.models import (
    User,
    StudentProfile,
    CompanyProfile,
    RecruitmentOpportunity,
    StudentApplication,
    RecruitmentRound,
    CandidateRoundEvaluation,
)


def _apply_recruiter_tenant_isolation(execute_state):
    if not execute_state.is_select:
        return

    if not has_request_context():
        return

    endpoint = request.endpoint or ""

    # Only apply these restrictions to recruiter portal requests.
    if not endpoint.startswith("company."):
        return

    if not current_user.is_authenticated:
        return

    if current_user.role != "company":
        return

    institution_id = current_user.institution_id
    company_profile = current_user.company_profile

    if institution_id is None or company_profile is None:
        abort(403)

    company_profile_id = company_profile.id

    if company_profile_id is None:
        abort(403)

    # All User records returned during recruiter requests must belong
    # to the recruiter's institution.
    options = [
        with_loader_criteria(
            User,
            lambda cls: cls.institution_id == institution_id,
            include_aliases=True,
        ),

        # Student profiles must belong to the same institution.
        with_loader_criteria(
            StudentProfile,
            lambda cls: cls.user_id.in_(
                select(User.id).where(
                    User.institution_id == institution_id
                )
            ),
            include_aliases=True,
        ),

        # Recruiters can only access their own company profile.
        with_loader_criteria(
            CompanyProfile,
            lambda cls: cls.id == company_profile_id,
            include_aliases=True,
        ),

        # Recruiters can only access their own opportunities.
        with_loader_criteria(
            RecruitmentOpportunity,
            lambda cls: cls.company_profile_id == company_profile_id,
            include_aliases=True,
        ),

        # Applications must belong to students at the same institution
        # AND opportunities owned by the current company.
        with_loader_criteria(
            StudentApplication,
            lambda cls: exists(
                select(1)
                .select_from(StudentProfile)
                .join(User, StudentProfile.user_id == User.id)
                .where(
                    StudentProfile.id == cls.student_profile_id,
                    User.institution_id == institution_id,
                )
            )
            & cls.opportunity_id.in_(
                select(RecruitmentOpportunity.id).where(
                    RecruitmentOpportunity.company_profile_id
                    == company_profile_id
                )
            ),
            include_aliases=True,
        ),

        # Recruitment rounds must belong to the recruiter's opportunities.
        with_loader_criteria(
            RecruitmentRound,
            lambda cls: cls.opportunity_id.in_(
                select(RecruitmentOpportunity.id).where(
                    RecruitmentOpportunity.company_profile_id
                    == company_profile_id
                )
            ),
            include_aliases=True,
        ),

        # Candidate evaluations must belong to the recruiter's recruitment
        # rounds and to students from the same institution.
        with_loader_criteria(
            CandidateRoundEvaluation,
            lambda cls: cls.recruitment_round_id.in_(
                select(RecruitmentRound.id).where(
                    RecruitmentRound.opportunity_id.in_(
                        select(RecruitmentOpportunity.id).where(
                            RecruitmentOpportunity.company_profile_id
                            == company_profile_id
                        )
                    )
                )
            )
            & cls.application_id.in_(
                select(StudentApplication.id).where(
                    StudentApplication.student_profile_id.in_(
                        select(StudentProfile.id)
                        .join(User, StudentProfile.user_id == User.id)
                        .where(User.institution_id == institution_id)
                    )
                )
            ),
            include_aliases=True,
        ),
    ]

    execute_state.statement = execute_state.statement.options(*options)


def install_tenant_security():
    """Install the listener once for the application's SQLAlchemy sessions."""

    if not event.contains(
        Session,
        "do_orm_execute",
        _apply_recruiter_tenant_isolation,
    ):
        event.listen(
            Session,
            "do_orm_execute",
            _apply_recruiter_tenant_isolation,
        )


install_tenant_security()
