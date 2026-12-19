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


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
