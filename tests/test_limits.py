"""Rate limits key on the visitor's address, also behind Cloudflare and nginx."""

import pytest
from starlette.requests import Request

from api.limits import client_address
from core.config import get_settings


def request(headers: dict[str, str], client: str = "172.18.0.5") -> Request:
    return Request(
        {
            "type": "http",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": (client, 1234),
        }
    )


def test_proxy_headers_are_ignored_by_default() -> None:
    assert client_address(request({"CF-Connecting-IP": "203.0.113.7"})) == "172.18.0.5"


def test_behind_a_trusted_proxy_the_visitor_address_is_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)

    assert client_address(request({"CF-Connecting-IP": "203.0.113.7"})) == "203.0.113.7"
    assert client_address(request({"X-Forwarded-For": "198.51.100.2, 10.0.0.1"})) == "198.51.100.2"
    assert client_address(request({})) == "172.18.0.5"
