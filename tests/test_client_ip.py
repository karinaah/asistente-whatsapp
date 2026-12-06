import pytest

from fastapi import HTTPException, Request

from app.config.client_ip import resolve_client_ip
from app.config.settings import settings


def build_request(headers=None, client_ip="203.0.113.10"):

    return Request({
        "type": "http",
        "method": "POST",
        "path": "/auth/login",
        "headers": headers or [],
        "client": (client_ip, 12345),
    })


@pytest.fixture
def cloudflare_mode(monkeypatch):

    monkeypatch.setattr(
        settings,
        "environment",
        "production",
    )

    monkeypatch.setattr(
        settings,
        "login_client_ip_source",
        "cloudflare",
    )


def test_cloudflare_valid_ip(cloudflare_mode):

    request = build_request([
        (b"cf-connecting-ip", b"203.0.113.20"),
    ])

    assert resolve_client_ip(request) == "203.0.113.20"


def test_cloudflare_ignores_spoofed_forwarded_ip(
    cloudflare_mode,
):

    request = build_request(
        headers=[
            (b"cf-connecting-ip", b"203.0.113.20"),
            (b"x-forwarded-for", b"192.0.2.123"),
        ],
        client_ip="192.0.2.123",
    )

    assert resolve_client_ip(request) == "203.0.113.20"


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [(b"cf-connecting-ip", b"invalid")],
        [(b"cf-connecting-ip", b"")],
        [(b"cf-connecting-ip", b"192.0.2.1,192.0.2.2")],
        [
            (b"cf-connecting-ip", b"192.0.2.1"),
            (b"cf-connecting-ip", b"192.0.2.2"),
        ],
        [(b"x-forwarded-for", b"192.0.2.123")],
    ],
)
def test_cloudflare_rejects_invalid_headers(
    cloudflare_mode,
    headers,
):

    with pytest.raises(HTTPException) as exc:

        resolve_client_ip(build_request(headers))

    assert exc.value.status_code == 403


def test_cloudflare_ipv6(cloudflare_mode):

    request = build_request([
        (b"cf-connecting-ip", b"2001:db8::1"),
    ])

    assert resolve_client_ip(request) == "2001:db8::1"


def test_cloudflare_mapped_ipv4(cloudflare_mode):

    request = build_request([
        (b"cf-connecting-ip", b"::ffff:192.0.2.1"),
    ])

    assert resolve_client_ip(request) == "192.0.2.1"


def test_local_direct_ip(monkeypatch):

    monkeypatch.setattr(
        settings, "environment", "development"
    )

    monkeypatch.setattr(
        settings, "login_client_ip_source", "direct"
    )

    request = build_request([
        (b"x-forwarded-for", b"192.0.2.123"),
        (b"cf-connecting-ip", b"192.0.2.124"),
    ])

    assert resolve_client_ip(request) == "203.0.113.10"


def test_production_rejects_direct_mode(monkeypatch):

    monkeypatch.setattr(
        settings, "environment", "production"
    )

    monkeypatch.setattr(
        settings, "login_client_ip_source", "direct"
    )

    with pytest.raises(HTTPException) as exc:

        resolve_client_ip(build_request())

    assert exc.value.status_code == 503