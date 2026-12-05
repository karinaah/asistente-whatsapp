from datetime import datetime
from getpass import getpass

from sqlalchemy import select, update
from sqlalchemy.engine import make_url

from app.config.database import DATABASE_URL, SessionLocal
from app.models.user_db import UserDB
from app.models.auth_session_db import AuthSessionDB
from app.services.password_service import PasswordService


MIN_PASSWORD_LENGTH = 12


def show_database():
    """Identifica la base de datos sin exponer credenciales."""

    url = make_url(DATABASE_URL)

    print("\nBase de datos:", url.get_backend_name())
    print("Nombre:", url.database)

    if url.host:
        print("Servidor:", url.host)


def read_password():
    """Solicita y valida una nueva contraseña."""

    password = getpass("Nueva contraseña: ")

    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"La contraseña debe tener al menos "
            f"{MIN_PASSWORD_LENGTH} caracteres."
        )

    confirmation = getpass("Confirmar contraseña: ")

    if password != confirmation:
        raise ValueError("Las contraseñas no coinciden.")

    return password


def normalize_email(email):
    """Normaliza y valida el correo electrónico."""

    email = email.strip().lower()

    if not email or "@" not in email:
        raise ValueError("Correo electrónico inválido.")

    if len(email) > 254:
        raise ValueError("Correo electrónico demasiado largo.")

    return email


def revoke_user_sessions(db, user_id):
    """Revoca todas las sesiones activas del usuario."""

    result = db.execute(
        update(AuthSessionDB)
        .where(
            AuthSessionDB.user_id == user_id,
            AuthSessionDB.revoked_at.is_(None),
        )
        .values(
            revoked_at=datetime.utcnow()
        )
    )

    return result.rowcount


def enable_authentication(db):
    """Habilita autenticación para un usuario antiguo."""

    user_id = int(input("ID del usuario existente: "))

    user = db.get(UserDB, user_id)

    if user is None:
        raise ValueError("Usuario no encontrado.")

    if user.email is not None or user.password_hash is not None:
        raise ValueError(
            "El usuario ya tiene credenciales o requiere revisión. "
            "Utiliza la opción de restablecer contraseña "
            "si tiene un correo registrado."
        )

    email = normalize_email(
        input("Correo electrónico: ")
    )

    existing_user = db.scalar(
        select(UserDB).where(
            UserDB.email == email
        )
    )

    if existing_user is not None:
        raise ValueError("El correo ya está registrado.")

    name = input(
        "Nombre del usuario (opcional): "
    ).strip()

    if len(name) > 100:
        raise ValueError("Nombre demasiado largo.")

    password = read_password()

    print(f"\nUsuario seleccionado: {user.id}")
    print(f"Correo: {email}")

    confirmation = input(
        "Escribe CONFIRMAR para continuar: "
    )

    if confirmation.strip().upper() != "CONFIRMAR":
        print("Operación cancelada.")
        return

    user.email = email

    if name:
        user.name = name

    user.password_hash = (
        PasswordService().hash_password(password)
    )

    user.updated_at = datetime.now()

    revoked = revoke_user_sessions(
        db,
        user.id,
    )

    db.commit()

    print("\n[OK] Autenticación habilitada.")
    print(f"[OK] ID de usuario conservado: {user_id}")
    print(f"[OK] Sesiones revocadas: {revoked}")
    print("[OK] Datos existentes conservados.")


def reset_password(db):
    """Restablece la contraseña de un usuario registrado."""

    email = normalize_email(
        input("Correo electrónico: ")
    )

    user = db.scalar(
        select(UserDB).where(
            UserDB.email == email
        )
    )

    if user is None:
        raise ValueError("Usuario no encontrado.")

    password = read_password()

    print(f"\nUsuario seleccionado: {user.id}")
    print(f"Correo: {user.email}")

    confirmation = input(
        "Escribe CONFIRMAR para continuar: "
    )

    if confirmation.strip().upper() != "CONFIRMAR":
        print("Operación cancelada.")
        return

    user.password_hash = (
        PasswordService().hash_password(password)
    )

    user.updated_at = datetime.now()

    revoked = revoke_user_sessions(
        db,
        user.id,
    )

    db.commit()

    print("\n[OK] Contraseña actualizada.")
    print(f"[OK] Sesiones revocadas: {revoked}")


def main():

    print("=" * 50)
    print("AURA - Administración de credenciales")
    print("=" * 50)

    show_database()

    print("\n1. Habilitar autenticación de usuario existente")
    print("2. Restablecer contraseña")
    print("0. Salir")

    option = input("\nSeleccione una opción: ").strip()

    if option == "0":
        return

    if option not in {"1", "2"}:
        print("Opción inválida.")
        return

    with SessionLocal() as db:

        try:

            if option == "1":
                enable_authentication(db)

            elif option == "2":
                reset_password(db)

        except ValueError as error:

            db.rollback()
            print(f"\n[ERROR] {error}")

        except Exception as error:

            db.rollback()

            print(
                "\n[ERROR] No se pudo completar la operación."
            )

            print(
                f"Tipo de error: {type(error).__name__}"
            )

        except KeyboardInterrupt:

            db.rollback()
            print("\nOperación cancelada.")


if __name__ == "__main__":
    main()