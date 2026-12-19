from pathlib import Path

import click
from flask import Flask, jsonify
from sqlalchemy import select

from config import Config
from app.extensions import csrf, db, login_manager


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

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

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)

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

    return app
