import ast
from pathlib import Path

path = Path("app/company/routes.py")
source = path.read_text()
tree = ast.parse(source)

# Identify the existing company blueprint.
blueprint_name = None

for node in ast.walk(tree):
    if isinstance(node, ast.Assign):
        if any(
            isinstance(target, ast.Name)
            for target in node.targets
        ):
            if (
                isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "Blueprint"
            ):
                blueprint_name = next(
                    target.id
                    for target in node.targets
                    if isinstance(target, ast.Name)
                )
                break

if not blueprint_name:
    raise SystemExit("Could not safely identify the company blueprint. No changes made.")

functions = {
    node.name
    for node in ast.walk(tree)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}

required = {"student_directory", "student_portfolio"}
missing = required - functions

if missing:
    raise SystemExit(
        f"Expected recruiter functions not found: {', '.join(sorted(missing))}. "
        "No changes made."
    )

marker = "# GRADIENT TENANT ISOLATION GUARD"

if marker in source:
    print("Tenant isolation guard already exists. No duplicate added.")
    raise SystemExit(0)

patch = f'''

{marker}

@{blueprint_name}.before_app_request
def _gradient_company_tenant_guard():
    from flask import abort, g, request
    from flask_login import current_user
    from sqlalchemy import event
    from sqlalchemy.orm import with_loader_criteria
    from app.extensions import db
    from app.models import User, StudentProfile

    endpoint = request.endpoint

    if endpoint not in {{
        "{blueprint_name.split('_')[0]}.student_directory",
        "{blueprint_name.split('_')[0]}.student_portfolio",
    }}:
        return None

    if not current_user.is_authenticated:
        return None

    if current_user.role != "company":
        abort(403)

    institution_id = current_user.institution_id

    if institution_id is None:
        abort(403)

    # Explicitly verify portfolio ownership before the view executes.
    if endpoint.endswith(".student_portfolio"):
        profile_id = (request.view_args or {{}}).get("student_profile_id")

        if profile_id is None:
            abort(404)

        profile = (
            StudentProfile.query
            .join(User, StudentProfile.user_id == User.id)
            .filter(
                StudentProfile.id == profile_id,
                User.institution_id == institution_id,
            )
            .first()
        )

        if profile is None:
            abort(404)

    # Restrict User entities returned by the student directory query.
    if endpoint.endswith(".student_directory"):
        session = db.session()

        def _apply_company_tenant_filter(execute_state):
            if execute_state.is_select:
                execute_state.statement = execute_state.statement.options(
                    with_loader_criteria(
                        User,
                        User.institution_id == institution_id,
                        include_aliases=True,
                    )
                )

        event.listen(session, "do_orm_execute", _apply_company_tenant_filter)

        if not hasattr(g, "_gradient_tenant_listeners"):
            g._gradient_tenant_listeners = []

        g._gradient_tenant_listeners.append(
            (session, _apply_company_tenant_filter)
        )

    return None


@{blueprint_name}.teardown_request
def _gradient_remove_tenant_filter(error=None):
    from flask import g
    from sqlalchemy import event

    for session, listener in getattr(
        g, "_gradient_tenant_listeners", []
    ):
        try:
            event.remove(session, "do_orm_execute", listener)
        except Exception:
            pass

    g._gradient_tenant_listeners = []
'''

backup = path.with_name("routes.py.tenant-backup")

if not backup.exists():
    backup.write_text(source)

path.write_text(source.rstrip() + "\n" + patch)

print(f"Tenant security guard added to {path}.")
print(f"Detected blueprint: {blueprint_name}")
print(f"Backup preserved at: {backup}")
