import ast
from pathlib import Path


def test_main_does_not_create_database_tables():
    """Importar app.main no debe crear tablas automáticamente."""

    project_root = Path(__file__).resolve().parents[1]
    main_file = project_root / "app" / "main.py"

    source = main_file.read_text(encoding="utf-8")
    tree = ast.parse(source)

    create_all_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "create_all"
    ]

    assert not create_all_calls, (
        "app/main.py no debe ejecutar create_all(). "
        "Las migraciones de base de datos deben gestionarse "
        "fuera del inicio de FastAPI."
    )