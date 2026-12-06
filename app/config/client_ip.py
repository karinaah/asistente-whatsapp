from ipaddress import ip_address

from fastapi import HTTPException, Request

from app.config.settings import settings


def normalize_client_ip(value: str) -> str:

    try:
        address = ip_address(value.strip())

        if getattr(address, "ipv4_mapped", None):
            address = address.ipv4_mapped

        return str(address)

    except ValueError:
        raise HTTPException(
            status_code=403,
            detail="No fue posible validar el origen de la solicitud.",
        )


def resolve_client_ip(request: Request) -> str:

    source = settings.login_client_ip_source

    if source == "cloudflare":

        values = request.headers.getlist(
            "cf-connecting-ip"
        )

        if len(values) != 1:
            raise HTTPException(
                status_code=403,
                detail="No fue posible validar el origen de la solicitud.",
            )

        return normalize_client_ip(values[0])

    if source == "direct" and not settings.is_production:

        if request.client is None:
            return "unknown"

        return request.client.host

    raise HTTPException(
        status_code=503,
        detail="Configuración de autenticación no disponible.",
    )