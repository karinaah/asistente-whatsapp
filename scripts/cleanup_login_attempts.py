from sqlalchemy.engine import make_url

from app.config.database import DATABASE_URL
from app.services.login_maintenance_service import (
    LoginMaintenanceService,
)


def main() -> None:

    database_url = make_url(DATABASE_URL)

    print("\n===== MANTENIMIENTO AURA =====")

    print(
        "Motor:",
        database_url.get_backend_name(),
    )

    print(
        "Base de datos:",
        database_url.database,
    )

    print(
        "Servidor:",
        database_url.host or "Local",
    )

    confirmation = input(
        "\nEscribe CONFIRMAR para eliminar "
        "los contadores expirados: "
    )

    if confirmation.strip().upper() != "CONFIRMAR":

        print("Operación cancelada.")

        return

    deleted_count = (
        LoginMaintenanceService().cleanup_once()
    )

    print(
        f"\nContadores eliminados: {deleted_count}"
    )

    print("Mantenimiento completado.")


if __name__ == "__main__":

    main()