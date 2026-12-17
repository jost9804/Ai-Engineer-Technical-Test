from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from core.config import get_settings


def client_address(request: Request) -> str:
    """The visitor's address, also when the app runs behind Cloudflare and nginx."""
    if get_settings().trust_proxy_headers:
        forwarded = (
            request.headers.get("cf-connecting-ip")
            or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        )
        if forwarded:
            return forwarded
    return get_remote_address(request)


limiter = Limiter(key_func=client_address, default_limits=[get_settings().rate_limit_default])
