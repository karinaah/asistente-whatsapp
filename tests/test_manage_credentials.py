import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.database import Base
from app.models.user_db import UserDB
from app.models.auth_session_db import AuthSessionDB
from app.services.user_service import UserService
from app.services.password_service import PasswordService
from app.services.auth_session_service import AuthSessionService

from scripts import manage_credentials


OLD_PASSWORD = "OldPassword123!"
NEW_PASSWORD = "NewPassword456!"


@pytest.fixture
def db():

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    with TestingSessionLocal() as session:
        yield session

    engine.dispose()


def mock_inputs(monkeypatch, inputs, passwords=()):

    input_values = iter(inputs)
    password_values = iter(passwords)

    monkeypatch.setattr(
        "builtins.input",
        lambda prompt="": next(input_values),
    )

    monkeypatch.setattr(
        manage_credentials,
        "getpass",
        lambda prompt="": next(password_values),
    )


def create_registered_user(
    db,
    email="user@example.com",
):

    return UserService().register_user(
        db=db,
        email=email,
        password=OLD_PASSWORD,
        name="Usuario Test",
    )


def test_enable_legacy_user(db, monkeypatch):

    user = UserDB(name="Usuario antiguo")

    db.add(user)
    db.commit()

    original_id = user.id

    mock_inputs(
        monkeypatch,
        inputs=[
            str(original_id),
            "  LEGACY@example.com  ",
            "",
            "confirmar",
        ],
        passwords=[
            NEW_PASSWORD,
            NEW_PASSWORD,
        ],
    )

    manage_credentials.enable_authentication(db)

    db.refresh(user)

    assert user.id == original_id
    assert user.name == "Usuario antiguo"
    assert user.email == "legacy@example.com"

    assert PasswordService().verify_password(
        NEW_PASSWORD,
        user.password_hash,
    )

    authenticated = UserService().authenticate_user(
        db=db,
        email="legacy@example.com",
        password=NEW_PASSWORD,
    )

    assert authenticated is not None
    assert authenticated.id == original_id


def test_reset_password(db, monkeypatch):

    user = create_registered_user(db)

    original_hash = user.password_hash

    mock_inputs(
        monkeypatch,
        inputs=[
            user.email,
            "CONFIRMAR",
        ],
        passwords=[
            NEW_PASSWORD,
            NEW_PASSWORD,
        ],
    )

    manage_credentials.reset_password(db)

    db.refresh(user)

    assert user.password_hash != original_hash

    assert UserService().authenticate_user(
        db=db,
        email=user.email,
        password=OLD_PASSWORD,
    ) is None

    assert UserService().authenticate_user(
        db=db,
        email=user.email,
        password=NEW_PASSWORD,
    ) is not None


def test_reset_password_revokes_all_sessions(
    db,
    monkeypatch,
):

    user = create_registered_user(db)

    service = AuthSessionService()

    token_one, _ = service.create_session(
        db=db,
        user_id=user.id,
    )

    token_two, _ = service.create_session(
        db=db,
        user_id=user.id,
    )

    assert service.validate_session(
        db=db,
        token=token_one,
    ) is not None

    assert service.validate_session(
        db=db,
        token=token_two,
    ) is not None

    mock_inputs(
        monkeypatch,
        inputs=[user.email, "CONFIRMAR"],
        passwords=[NEW_PASSWORD, NEW_PASSWORD],
    )

    manage_credentials.reset_password(db)

    assert service.validate_session(
        db=db,
        token=token_one,
    ) is None

    assert service.validate_session(
        db=db,
        token=token_two,
    ) is None


def test_reset_password_preserves_other_users(
    db,
    monkeypatch,
):

    user_one = create_registered_user(
        db,
        email="one@example.com",
    )

    user_two = create_registered_user(
        db,
        email="two@example.com",
    )

    original_hash = user_two.password_hash

    service = AuthSessionService()

    token_one, _ = service.create_session(
        db=db,
        user_id=user_one.id,
    )

    token_two, _ = service.create_session(
        db=db,
        user_id=user_two.id,
    )

    mock_inputs(
        monkeypatch,
        inputs=[user_one.email, "CONFIRMAR"],
        passwords=[NEW_PASSWORD, NEW_PASSWORD],
    )

    manage_credentials.reset_password(db)

    db.refresh(user_two)

    assert user_two.password_hash == original_hash

    assert service.validate_session(
        db=db,
        token=token_one,
    ) is None

    assert service.validate_session(
        db=db,
        token=token_two,
    ) is not None


def test_enable_rejects_duplicate_email(
    db,
    monkeypatch,
):

    registered = create_registered_user(db)

    legacy = UserDB(name="Usuario antiguo")

    db.add(legacy)
    db.commit()

    mock_inputs(
        monkeypatch,
        inputs=[
            str(legacy.id),
            registered.email,
        ],
    )

    with pytest.raises(
        ValueError,
        match="ya está registrado",
    ):
        manage_credentials.enable_authentication(db)

    db.refresh(legacy)

    assert legacy.email is None
    assert legacy.password_hash is None


def test_rejects_short_password(monkeypatch):

    mock_inputs(
        monkeypatch,
        inputs=[],
        passwords=["short"],
    )

    with pytest.raises(
        ValueError,
        match="al menos",
    ):
        manage_credentials.read_password()


def test_rejects_mismatched_passwords(monkeypatch):

    mock_inputs(
        monkeypatch,
        inputs=[],
        passwords=[
            NEW_PASSWORD,
            OLD_PASSWORD,
        ],
    )

    with pytest.raises(
        ValueError,
        match="no coinciden",
    ):
        manage_credentials.read_password()


def test_reset_rejects_unknown_user(
    db,
    monkeypatch,
):

    mock_inputs(
        monkeypatch,
        inputs=["unknown@example.com"],
    )

    with pytest.raises(
        ValueError,
        match="Usuario no encontrado",
    ):
        manage_credentials.reset_password(db)


def test_cancel_reset_preserves_credentials(
    db,
    monkeypatch,
):

    user = create_registered_user(db)

    original_hash = user.password_hash

    service = AuthSessionService()

    token, _ = service.create_session(
        db=db,
        user_id=user.id,
    )

    mock_inputs(
        monkeypatch,
        inputs=[user.email, "CANCELAR"],
        passwords=[NEW_PASSWORD, NEW_PASSWORD],
    )

    manage_credentials.reset_password(db)

    db.refresh(user)

    assert user.password_hash == original_hash

    assert service.validate_session(
        db=db,
        token=token,
    ) is not None


def test_cancel_enable_preserves_legacy_user(
    db,
    monkeypatch,
):

    user = UserDB(name="Usuario antiguo")

    db.add(user)
    db.commit()

    mock_inputs(
        monkeypatch,
        inputs=[
            str(user.id),
            "legacy@example.com",
            "Nuevo nombre",
            "CANCELAR",
        ],
        passwords=[NEW_PASSWORD, NEW_PASSWORD],
    )

    manage_credentials.enable_authentication(db)

    db.refresh(user)

    assert user.email is None
    assert user.password_hash is None
    assert user.name == "Usuario antiguo"


def test_enable_rejects_registered_user(
    db,
    monkeypatch,
):

    user = create_registered_user(db)

    original_hash = user.password_hash

    mock_inputs(
        monkeypatch,
        inputs=[str(user.id)],
    )

    with pytest.raises(
        ValueError,
        match="ya tiene credenciales",
    ):
        manage_credentials.enable_authentication(db)

    db.refresh(user)

    assert user.password_hash == original_hash


def test_enable_rejects_unknown_user(
    db,
    monkeypatch,
):

    mock_inputs(
        monkeypatch,
        inputs=["99999"],
    )

    with pytest.raises(
        ValueError,
        match="Usuario no encontrado",
    ):
        manage_credentials.enable_authentication(db)


@pytest.mark.parametrize(
    "email",
    [
        "",
        "invalid-email",
        "a" * 250 + "@example.com",
    ],
)
def test_rejects_invalid_email(email):

    with pytest.raises(ValueError):
        manage_credentials.normalize_email(email)