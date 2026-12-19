from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.models import CompanyProfile

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@admin_bp.get("/dashboard")
@admin_required
def dashboard():
    pending_count = db.session.scalar(
        select(db.func.count()).select_from(CompanyProfile).where(
            CompanyProfile.verification_status == "pending"
        )
    )

    verified_count = db.session.scalar(
        select(db.func.count()).select_from(CompanyProfile).where(
            CompanyProfile.verification_status == "verified"
        )
    )

    rejected_count = db.session.scalar(
        select(db.func.count()).select_from(CompanyProfile).where(
            CompanyProfile.verification_status == "rejected"
        )
    )

    return render_template(
        "admin/dashboard.html",
        pending_count=pending_count,
        verified_count=verified_count,
        rejected_count=rejected_count,
    )


@admin_bp.get("/companies")
@admin_required
def companies():
    status = "pending"

    records = db.session.execute(
        select(CompanyProfile)
        .where(CompanyProfile.verification_status == status)
        .order_by(CompanyProfile.id.desc())
    ).scalars().all()

    return render_template(
        "admin/companies.html",
        companies=records,
    )


@admin_bp.post("/companies/<int:company_id>/approve")
@admin_required
def approve_company(company_id):
    company = db.session.get(CompanyProfile, company_id)

    if company is None:
        abort(404)

    if company.verification_status != "pending":
        flash("This company is no longer awaiting verification.", "warning")
        return redirect(url_for("admin.companies"))

    company.verification_status = "verified"
    db.session.commit()

    flash(
        f"{company.company_name} has been approved.",
        "success",
    )
    return redirect(url_for("admin.companies"))


@admin_bp.post("/companies/<int:company_id>/reject")
@admin_required
def reject_company(company_id):
    company = db.session.get(CompanyProfile, company_id)

    if company is None:
        abort(404)

    if company.verification_status != "pending":
        flash("This company is no longer awaiting verification.", "warning")
        return redirect(url_for("admin.companies"))

    company.verification_status = "rejected"
    db.session.commit()

    flash(
        f"{company.company_name} has been rejected.",
        "info",
    )
    return redirect(url_for("admin.companies"))
