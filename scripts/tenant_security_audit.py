import ast
from pathlib import Path

TARGETS = {
    "student_directory",
    "student_portfolio",
}

path = Path("app/company/routes.py")
source = path.read_text()
tree = ast.parse(source)

print("\n========== GRADIENT TENANT SECURITY AUDIT ==========")

for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if node.name not in TARGETS:
            continue

        function_source = ast.get_source_segment(source, node) or ""
        has_institution_filter = "institution_id" in function_source
        has_user_join = "User" in function_source
        has_query = any(
            token in function_source
            for token in (".query", "select(", ".join(")
        )

        print(f"\nRoute function: {node.name}")
        print(f"  Query detected: {'YES' if has_query else 'NOT DETECTED'}")
        print(f"  User reference: {'YES' if has_user_join else 'NOT DETECTED'}")
        print(
            "  Institution filter reference: "
            + ("YES" if has_institution_filter else "NO")
        )

        if not has_institution_filter:
            print("  REVIEW REQUIRED: verify tenant filtering before release.")

print("\nAudit completed. No application source files were modified.")
