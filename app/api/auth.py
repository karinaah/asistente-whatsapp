import logging
from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config.auth_dependencies import AUTH_COOKIE_NAME
from app.config.dependencies import get_db
from app.config.settings import settings

from app.services.auth_session_service import AuthSessionService
from app.services.login_rate_limit_service import LoginRateLimitService
from app.services.user_service import UserService
router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)
templates = Jinja2Templates(directory="app/templates")
logger = logging.getLogger(__name__)

LOGIN_RATE_LIMIT_MESSAGE = (
    "Demasiados intentos de inicio de sesión. "
    "Inténtalo nuevamente más tarde."
)


def get_login_client_ip(request: Request) -> str:

    if request.client is None:
        return "unknown"

    return request.client.host

def require_public_registration() -> None:
    if not settings.public_registration_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        )


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str | None = None


class RegisterResponse(BaseModel):
    id: int
    email: str
    name: str | None = None

class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    message: str
    user_id: int

@router.get("/login")
def login_page(request: Request):

    probe = request.query_params.get("probe")

    if settings.is_production and probe in {
        "proxy-baseline",
        "proxy-forwarded",
        "proxy-cloudflare",
        "proxy-mobile",
    }:
        logger.info(
            "PROXY_DIAGNOSTIC | probe=%s | client=%r | "
            "xff=%r | cf_ip=%r | true_ip=%r",
            probe,
            request.client.host if request.client else None,
            request.headers.getlist("x-forwarded-for"),
            request.headers.getlist("cf-connecting-ip"),
            request.headers.getlist("true-client-ip"),
        )

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "error": None,
            "public_registration_enabled": (
                settings.public_registration_enabled
            ),
        },
    )

@router.get(
    "/register",
    dependencies=[Depends(require_public_registration)],
)
def register_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={
            "error": None,
        },
    )

@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_public_registration)],
)
def register(
    request: RegisterRequest,
    db: Session = Depends(get_db),
):
    service = UserService()

    try:
        user = service.register_user(
            db=db,
            email=request.email,
            password=request.password,
            name=request.name,
        )
    except ValueError as exc:
        message = str(exc)

        if "registrado" in message.lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=message,
        ) from exc

    return RegisterResponse(
        id=user.id,
        email=user.email,
        name=user.name,
    )

@router.post(
    "/login",
    response_model=LoginResponse,
)
def login(
    request: LoginRequest,
    response: Response,
    http_request: Request,
    db: Session = Depends(get_db),
):
    rate_limit_service = LoginRateLimitService()

    client_ip = get_login_client_ip(http_request)

    reservation = rate_limit_service.reserve_attempt(
        db=db,
        email=request.email,
        client_ip=client_ip,
    )

    if not reservation.allowed:
        raise HTTPException(
            status_code=429,
            detail=LOGIN_RATE_LIMIT_MESSAGE,
            headers={
                "Retry-After": str(
                    reservation.retry_after
                ),
                "Cache-Control": "no-store",
            },
        )

    user_service = UserService()

    user = user_service.authenticate_user(
        db=db,
        email=request.email,
        password=request.password,
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos",
        )

    rate_limit_service.reset_account(
        db=db,
        email=request.email,
        client_ip=client_ip,
        reservation=reservation,
    )

    session_service = AuthSessionService()

    token, auth_session = session_service.create_session(
        db=db,
        user_id=user.id,
    )

    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=session_service.SESSION_DURATION_DAYS * 24 * 60 * 60,
        path="/",
    )

    return LoginResponse(
        message="Inicio de sesión exitoso",
        user_id=user.id,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    token = request.cookies.get(AUTH_COOKIE_NAME)

    if token:
        session_service = AuthSessionService()

        session_service.revoke_session(
            db=db,
            token=token,
        )

    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )

    return {
        "message": "Sesión cerrada correctamente",
    }

@router.post("/logout/form")
def logout_form(
    request: Request,
    db: Session = Depends(get_db),
):
    response = RedirectResponse(
        url="/auth/login",
        status_code=303,
    )

    logout(
        request=request,
        response=response,
        db=db,
    )

    response.delete_cookie(
        key="aura_session_id",
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )

    response.headers["Cache-Control"] = "no-store"

    return response

@router.post("/login/form")
def login_form(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    rate_limit_service = LoginRateLimitService()

    client_ip = get_login_client_ip(request)

    reservation = rate_limit_service.reserve_attempt(
        db=db,
        email=email,
        client_ip=client_ip,
    )

    if not reservation.allowed:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": LOGIN_RATE_LIMIT_MESSAGE,
                "public_registration_enabled": (
                    settings.public_registration_enabled
                ),
            },
            status_code=429,
            headers={
                "Retry-After": str(
                    reservation.retry_after
                ),
                "Cache-Control": "no-store",
            },
        )

    user = UserService().authenticate_user(
        db=db,
        email=email,
        password=password,
    )

    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": "Correo o contraseña incorrectos",
                "public_registration_enabled": (
                    settings.public_registration_enabled
                ),
            },
            status_code=401,
        )

    rate_limit_service.reset_account(
        db=db,
        email=email,
        client_ip=client_ip,
        reservation=reservation,
    )

    session_service = AuthSessionService()

    token, _ = session_service.create_session(
        db=db,
        user_id=user.id,
    )

    response = RedirectResponse(
        url="/web",
        status_code=303,
    )

    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=session_service.SESSION_DURATION_DAYS * 24 * 60 * 60,
        path="/",
    )

    return response
@router.post(
    "/register/form",
    dependencies=[Depends(require_public_registration)],
)
def register_form(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    name: str | None = Form(None),
    db: Session = Depends(get_db),
):
    try:
        UserService().register_user(
            db=db,
            email=email,
            password=password,
            name=name or None,
        )

    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "error": str(exc),
            },
            status_code=400,
        )

    return RedirectResponse(
        url="/auth/login",
        status_code=303,
    )