"""
TenantMiddleware

Extracts the active tenant from the incoming request using a configurable
resolution chain (tried in order until one succeeds):

  1. X-Tenant-ID header         — explicit tenant header from API gateway
  2. Authorization Bearer JWT   — tenant_id claim inside a signed JWT
  3. Host subdomain             — acme.api.example.com → tenant_id = "acme"

Validated against the TenantRegistry before binding to context.
Sets TenantContext at request start and clears it after response —
ensuring no tenant context leaks between requests on the same worker.

Paths in BYPASS_PATHS skip tenant resolution (health checks, docs, etc.).
"""
import logging
from typing import Optional

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from sqlalchemy_multitenant.context import TenantContext
from sqlalchemy_multitenant.exceptions import TenantNotFoundError
from sqlalchemy_multitenant.registry import InMemoryTenantRegistry

logger = logging.getLogger(__name__)

BYPASS_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/tenants"}


class TenantMiddleware(BaseHTTPMiddleware):
    """
    Multi-tenant request context middleware.

    Args:
        registry:   TenantRegistry to validate resolved tenant IDs.
        jwt_secret: If provided, Bearer tokens are validated and the
                    'tenant_id' claim is extracted.
        header:     HTTP header name for explicit tenant ID (default X-Tenant-ID).
    """

    def __init__(self, app, registry: InMemoryTenantRegistry, jwt_secret: str = "", header: str = "X-Tenant-ID"):
        super().__init__(app)
        self._registry = registry
        self._jwt_secret = jwt_secret
        self._header = header

    async def dispatch(self, request: Request, call_next):
        if request.url.path in BYPASS_PATHS or request.url.path.startswith("/tenants"):
            return await call_next(request)

        tenant_id = await self._resolve(request)
        if not tenant_id:
            return JSONResponse(
                status_code=401,
                content={
                    "error": "tenant_required",
                    "message": (
                        f"Could not identify tenant. Provide {self._header} header, "
                        "a Bearer JWT with 'tenant_id' claim, or use a subdomain."
                    ),
                },
            )

        try:
            await self._registry.validate(tenant_id)
        except TenantNotFoundError as e:
            return JSONResponse(
                status_code=403,
                content={"error": "tenant_not_found", "message": str(e)},
            )

        TenantContext.set(tenant_id)
        request.state.tenant_id = tenant_id
        logger.debug("tenant_context_set tenant=%s path=%s", tenant_id, request.url.path)

        try:
            response = await call_next(request)
        finally:
            TenantContext.clear()

        response.headers["X-Tenant-ID"] = tenant_id
        return response

    async def _resolve(self, request: Request) -> Optional[str]:
        # 1. Explicit header
        tid = request.headers.get(self._header)
        if tid:
            return tid.strip().lower()

        # 2. Bearer JWT claim
        if self._jwt_secret:
            tid = self._extract_from_jwt(request)
            if tid:
                return tid

        # 3. Subdomain: acme.api.example.com → "acme"
        host = request.headers.get("host", "")
        parts = host.split(".")
        if len(parts) >= 3:
            subdomain = parts[0].lower()
            if subdomain not in ("www", "api", "app"):
                return subdomain

        return None

    def _extract_from_jwt(self, request: Request) -> Optional[str]:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth[7:]
        try:
            from jose import jwt
            payload = jwt.decode(token, self._jwt_secret, algorithms=["HS256"])
            return payload.get("tenant_id")
        except Exception:
            return None
