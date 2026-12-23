from pathlib import Path

import click
from flask import Flask, jsonify
from sqlalchemy import select, inspect, text

from config import Config
from app.extensions import csrf, db, login_manager


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    import os
    app.config["DEMO_MODE"] = os.getenv("DEMO_MODE", "0") == "1"
    app.config["DEMO_ACCOUNT_EMAILS"] = {
        "student": "demo.student@gradient.local",
        "company": "demo.company@gradient.local",
        "admin": "demo.admin@gradient.local",
    }

    # Enforce the request-size limit even when Flask already
    # defines MAX_CONTENT_LENGTH with a default value.
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
    app.config.setdefault(
        "PRIVATE_UPLOAD_FOLDER",
        str(Path(app.instance_path) / "private_uploads"),
    )
    Path(app.config["PRIVATE_UPLOAD_FOLDER"]).mkdir(
        parents=True, exist_ok=True
    )

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app.models import (
        AdminProfile,
        CompanyProfile,
        Institution,
        StudentProfile,
        User,
    )

    from app.auth.routes import auth_bp
    from app.admin.routes import admin_bp
    from app.student.routes import student_bp
    from app.company.routes import company_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(company_bp)

    from flask_login import current_user

    @app.context_processor
    def inject_gradient_demo_context():
        demo_emails = set(app.config.get("DEMO_ACCOUNT_EMAILS", {}).values())
        return {
            "demo_mode": app.config.get("DEMO_MODE", False),
            "is_demo_account": (
                current_user.is_authenticated
                and current_user.email in demo_emails
            ),
        }

    import json

    @app.template_filter("from_json")
    def from_json_filter(value):
        try:
            return json.loads(value or "{}")
        except (TypeError, ValueError):
            return {}


    @app.get("/health")
    def health():
        return jsonify({
            "status": "healthy",
            "application": "GRADIENT",
            "message": "Application is running."
        }), 200

    @app.cli.command("init-db")
    def init_db():
        """Create database tables and the initial institution."""
        db.create_all()

        institution = db.session.execute(
            select(Institution).filter_by(code="SRMIST")
        ).scalar_one_or_none()

        if institution is None:
            institution = Institution(
                name="SRM Institute of Science and Technology",
                code="SRMIST",
                email_domain="srmist.edu.in",
            )
            db.session.add(institution)
            db.session.commit()

        click.echo("GRADIENT database and institution initialized.")

    @app.cli.command("seed-demo")
    def seed_demo_accounts():
        """Create isolated, read-only demonstration accounts."""
        import secrets

        if not app.config.get("DEMO_MODE"):
            raise click.ClickException(
                "Demo account provisioning is disabled. Set DEMO_MODE=1."
            )

        institution = db.session.execute(
            select(Institution).filter_by(code="SRMIST")
        ).scalar_one_or_none()

        if institution is None:
            raise click.ClickException(
                "Institution missing. Run flask init-db first."
            )

        accounts = [
            {
                "role": "student",
                "email": "demo.student@gradient.local",
                "name": "Alex Morgan",
            },
            {
                "role": "company",
                "email": "demo.company@gradient.local",
                "name": "Jordan Lee",
            },
            {
                "role": "admin",
                "email": "demo.admin@gradient.local",
                "name": "Taylor Smith",
            },
        ]

        try:
            for item in accounts:
                user = db.session.execute(
                    select(User).filter_by(email=item["email"])
                ).scalar_one_or_none()

                if user is None:
                    user = User(
                        full_name=item["name"],
                        email=item["email"],
                        role=item["role"],
                        account_status="active",
                        institution_id=institution.id,
                    )
                    user.set_password(secrets.token_urlsafe(40))
                    db.session.add(user)
                    db.session.flush()
                elif user.role != item["role"]:
                    raise click.ClickException(
                        f"Demo account role mismatch for {item['email']}."
                    )

                user.account_status = "active"
                user.institution_id = institution.id

                if item["role"] == "student":
                    profile = db.session.execute(
                        select(StudentProfile).filter_by(user_id=user.id)
                    ).scalar_one_or_none()

                    if profile is None:
                        profile = StudentProfile(
                            user_id=user.id,
                            register_number="GRADIENT-DEMO-STUDENT",
                            department="Electronics and Communication Engineering",
                            programme="B.Tech",
                            academic_year="Third Year",
                            graduation_year=2028,
                            cgpa=8.5,
                            active_backlogs=0,
                            profile_completion=85,
                        )
                        db.session.add(profile)

                elif item["role"] == "company":
                    profile = db.session.execute(
                        select(CompanyProfile).filter_by(user_id=user.id)
                    ).scalar_one_or_none()

                    if profile is None:
                        profile = CompanyProfile(
                            user_id=user.id,
                            company_name="Nexora Technologies (Demo)",
                            industry="Information Technology",
                            website="https://example.com",
                            description=(
                                "Sample company account for demonstrating "
                                "GRADIENT recruitment workflows."
                            ),
                            verification_status="verified",
                        )
                        db.session.add(profile)
                    else:
                        profile.verification_status = "verified"

                elif item["role"] == "admin":
                    profile = db.session.execute(
                        select(AdminProfile).filter_by(user_id=user.id)
                    ).scalar_one_or_none()

                    if profile is None:
                        db.session.add(
                            AdminProfile(
                                user_id=user.id,
                                designation="Demo Placement Administrator",
                            )
                        )

            db.session.commit()

        except Exception:
            db.session.rollback()
            raise

        click.echo("GRADIENT demonstration accounts are ready.")
        click.echo("Student, Company and Admin demo accounts provisioned.")
        click.echo("Demo account passwords are not exposed.")

    @app.cli.command("create-admin")
    def create_admin():
        """Provision an administrator account from the terminal."""
        name = click.prompt("Administrator full name").strip()
        email = click.prompt("Administrator email").strip().lower()
        password = click.prompt(
            "Administrator password",
            hide_input=True,
            confirmation_prompt=True,
        )

        if not name or "@" not in email:
            raise click.ClickException("Enter a valid name and email.")

        if len(password) < 12:
            raise click.ClickException(
                "Administrator password must contain at least 12 characters."
            )

        existing = db.session.execute(
            select(User).filter_by(email=email)
        ).scalar_one_or_none()

        if existing:
            raise click.ClickException(
                "An account with this email already exists."
            )

        institution = db.session.execute(
            select(Institution).filter_by(code="SRMIST")
        ).scalar_one_or_none()

        user = User(
            full_name=name,
            email=email,
            role="admin",
            account_status="active",
            institution_id=institution.id if institution else None,
        )
        user.set_password(password)

        db.session.add(user)
        db.session.flush()

        profile = AdminProfile(
            user_id=user.id,
            designation="Placement Administrator",
        )
        db.session.add(profile)
        db.session.commit()

        click.echo("Administrator account created successfully.")


    @app.cli.command("provision-admin")
    def provision_admin_from_env():
        """Create the deployment administrator from protected environment variables."""
        name = os.getenv("GRADIENT_ADMIN_NAME", "").strip()
        email = os.getenv("GRADIENT_ADMIN_EMAIL", "").strip().lower()
        password = os.getenv("GRADIENT_ADMIN_PASSWORD", "")

        if not name or "@" not in email or len(password) < 12:
            raise click.ClickException(
                "Set GRADIENT_ADMIN_NAME, GRADIENT_ADMIN_EMAIL and "
                "a GRADIENT_ADMIN_PASSWORD of at least 12 characters."
            )

        if email in set(app.config["DEMO_ACCOUNT_EMAILS"].values()):
            raise click.ClickException(
                "The permanent administrator email cannot be a demo account."
            )

        existing = db.session.execute(
            select(User).filter_by(email=email)
        ).scalar_one_or_none()

        if existing:
            if existing.role != "admin":
                raise click.ClickException(
                    "That email already belongs to a non-admin account."
                )

            profile = db.session.execute(
                select(AdminProfile).filter_by(user_id=existing.id)
            ).scalar_one_or_none()

            if profile is None:
                db.session.add(AdminProfile(
                    user_id=existing.id,
                    designation="Placement Administrator",
                ))
                db.session.commit()

            click.echo("Administrator already exists; credentials were not changed.")
            return

        institution = db.session.execute(
            select(Institution).filter_by(code="SRMIST")
        ).scalar_one_or_none()

        user = User(
            full_name=name,
            email=email,
            role="admin",
            account_status="active",
            institution_id=institution.id if institution else None,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        db.session.add(AdminProfile(
            user_id=user.id,
            designation="Placement Administrator",
        ))
        db.session.commit()

        click.echo("Deployment administrator provisioned successfully.")


    @app.cli.command("migrate-application-documents")
    def migrate_application_documents():
        """Add private resume metadata columns without deleting existing data."""
        migrations = {
            "student_profiles": {
                "saved_resume_storage_name": "VARCHAR(255)",
                "saved_resume_original_filename": "VARCHAR(255)",
                "saved_resume_size_bytes": "INTEGER",
            },
            "student_applications": {
                "resume_storage_name": "VARCHAR(255)",
                "resume_original_filename": "VARCHAR(255)",
                "resume_size_bytes": "INTEGER",
            },
        }

        inspector = inspect(db.engine)
        existing_tables = set(inspector.get_table_names())

        with db.engine.begin() as connection:
            for table_name, columns in migrations.items():
                if table_name not in existing_tables:
                    raise click.ClickException(
                        f"Required table {table_name} does not exist. "
                        "Run flask init-db first."
                    )

                existing_columns = {
                    column["name"]
                    for column in inspect(db.engine).get_columns(table_name)
                }

                for column_name, column_type in columns.items():
                    if column_name not in existing_columns:
                        connection.execute(
                            text(
                                f"ALTER TABLE {table_name} "
                                f"ADD COLUMN {column_name} {column_type}"
                            )
                        )
                        click.echo(f"Added {table_name}.{column_name}")
                    else:
                        click.echo(f"Already exists: {table_name}.{column_name}")

        click.echo("Application document migration completed.")

    return app

