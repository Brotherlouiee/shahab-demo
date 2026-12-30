"""FastAPI composition root; transport routes are intentionally added in US-03.T04."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from redis import Redis
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware

from .accounts.access import AccountAccess, MockOtpProvider, OtpProvider
from .accounts.kavenegar import KavenegarOtpProvider
from .api.documentation import DocumentedFastAPI
from .api.errors import ApiError, ErrorCode, api_error_handler, error_payload
from .api.middleware import correlation_id_middleware
from .api.observability import OperationalMetrics, operational_observability_middleware
from .api.timing import development_timing_middleware
from .api.transport import transport_hardening_middleware
from .api.v1.adviser import (
    AdviserRead,
    LocalAdviserIdentity,
    available_banks,
    available_discovery,
    published_bindings,
    submit_local_question,
)
from .api.v1.adviser import router as adviser_router
from .api.v1.router import router as api_v1_router
from .application.tunnel_session import AdviserTunnel
from .core.config import AppEnvironment, Settings, get_settings
from .core.dependencies import get_questionnaire_configuration
from .core.logging import configure_logging
from .infrastructure.db.session import create_database_engine, create_session_factory
from .operations.authorization import OperationsAuthorizer
from .questionnaire.infrastructure.redis_cache import RedisQuestionnaireSessionCache
from .questionnaire.infrastructure.sqlalchemy_sessions import SqlAlchemyQuestionnaireSessionRepository


@asynccontextmanager
async def database_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Own the process-wide engine while request dependencies own sessions."""
    engine = None
    cache = None
    if app.state.settings.database_url_value:
        engine = create_database_engine(app.state.settings)
        app.state.database_engine = engine
        app.state.database_session_factory = create_session_factory(engine)
        bootstrap_session = app.state.database_session_factory()
        try:
            repository = SqlAlchemyQuestionnaireSessionRepository(
                bootstrap_session,
                get_questionnaire_configuration(),
            )
            app.state.questionnaire_reference_catalogue = repository.reference_catalogue
        finally:
            bootstrap_session.close()
    else:
        app.state.database_engine = None
        app.state.database_session_factory = None
        app.state.questionnaire_reference_catalogue = None
    if app.state.settings.redis_url_value:
        cache = RedisQuestionnaireSessionCache(
            Redis.from_url(app.state.settings.redis_url_value, decode_responses=True)
        )
    app.state.questionnaire_session_cache = cache
    server = None
    refresh_task = None
    try:
        binding = getattr(app.state, "adviser_read", None)
        runtime = binding.runtime if isinstance(binding, AdviserRead) else getattr(app.state, "adviser_runtime", None)
        bindings = binding if isinstance(binding, Mapping) else None
        if bindings:
            runtime = next(iter(bindings.values())).runtime
        if runtime is not None:
            targets = {bank: row.trace_tool for bank, row in bindings.items()} if bindings is not None else None
            tunnel = AdviserTunnel(
                binding.trace_tool if isinstance(binding, AdviserRead) else None, trace_targets=targets
            )
            app.state.adviser_tunnel = tunnel
            identity = getattr(app.state, "adviser_mcp_identity", None)
            if isinstance(identity, LocalAdviserIdentity) and app.state.settings.environment is AppEnvironment.LOCAL:
                if bindings is not None:
                    tunnel.bank_inventory = lambda: available_banks(app, identity)
                    tunnel.discovery_inventory = lambda: available_discovery(app, identity)

                async def submit_question(
                    question: str, bank: str, delivery_limit: int | None = None, continuation: str | None = None
                ) -> dict[str, object]:
                    return await submit_local_question(app, identity, question, bank, delivery_limit, continuation)

                server = asyncio.create_task(tunnel.serve(runtime, submit_question))
            else:
                server = asyncio.create_task(tunnel.serve(runtime))
            app.state.adviser_server = server
            refresh = getattr(app.state, "adviser_refresh", None)
            if refresh is not None:

                async def refresh_publications() -> None:
                    while True:
                        # File verification/validation is isolated from live request dispatch.
                        updated = await asyncio.to_thread(refresh)
                        if updated is not None:
                            checked = published_bindings(updated)
                            previous = app.state.adviser_read
                            revoked = {bank for bank, row in previous.items() if checked.get(bank) is not row}
                            # No await between snapshot swap and fencing old sessions.
                            app.state.adviser_read = checked
                            tunnel.refresh_publications({key: row.trace_tool for key, row in checked.items()}, revoked)
                        await asyncio.sleep(1)

                refresh_task = asyncio.create_task(refresh_publications())
        yield
    finally:
        if refresh_task is not None:
            refresh_task.cancel()
            await asyncio.gather(refresh_task, return_exceptions=True)
        if server is not None:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)
        if cache is not None:
            cache.close()
        if engine is not None:
            engine.dispose()


def create_app(
    settings: Settings | None = None,
    *,
    adviser_read: AdviserRead | Mapping[str, AdviserRead] | None = None,
    adviser_runtime: object | None = None,
    adviser_mcp_identity: LocalAdviserIdentity | None = None,
    adviser_refresh: Callable[[], Mapping[str, AdviserRead] | None] | None = None,
) -> FastAPI:
    """Compose the API without importing domain, ORM, or feature implementation code."""
    active_settings = settings or get_settings()
    logger = configure_logging(active_settings.log_level)
    app = DocumentedFastAPI(
        title=active_settings.app_name,
        debug=active_settings.debug,
        docs_url=None,
        redoc_url="/redoc" if active_settings.docs_enabled else None,
        openapi_url=f"{active_settings.api_v1_prefix}/openapi.json" if active_settings.docs_enabled else None,
        lifespan=database_lifespan,
    )
    app.middleware("http")(transport_hardening_middleware)
    app.middleware("http")(operational_observability_middleware)
    app.middleware("http")(correlation_id_middleware)
    app.middleware("http")(development_timing_middleware)
    app.add_exception_handler(ApiError, api_error_handler)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, error: StarletteHTTPException) -> JSONResponse:
        code = (
            ErrorCode.NOT_FOUND
            if error.status_code == 404
            else ErrorCode.FORBIDDEN
            if error.status_code == 403
            else ErrorCode.INVALID_REQUEST
        )
        message = "Resource not found." if error.status_code == 404 else "Request could not be completed."
        return JSONResponse(status_code=error.status_code, content=error_payload(request, code=code, message=message))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, _: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_payload(request, code=ErrorCode.INVALID_REQUEST, message="Request validation failed."),
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, _: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=error_payload(request, code=ErrorCode.INTERNAL_ERROR, message="An unexpected error occurred."),
        )

    app.include_router(api_v1_router, prefix=active_settings.api_v1_prefix)
    if active_settings.environment in (AppEnvironment.LOCAL, AppEnvironment.TEST):
        app.state.adviser_read = published_bindings(adviser_read) if isinstance(adviser_read, Mapping) else adviser_read
        app.state.adviser_runtime = adviser_runtime
        if adviser_refresh is not None and (
            active_settings.environment is not AppEnvironment.LOCAL
            or not isinstance(adviser_read, Mapping)
            or adviser_mcp_identity is None
        ):
            raise ValueError("dynamic publication requires the existing local owner path")
        app.state.adviser_refresh = adviser_refresh
        app.state.adviser_mcp_identity = (
            adviser_mcp_identity if active_settings.environment is AppEnvironment.LOCAL else None
        )
        app.include_router(adviser_router, prefix=active_settings.api_v1_prefix)
    if active_settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(active_settings.cors_allowed_origins),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Shahab-Readiness-Token"],
        )
    if active_settings.docs_enabled:

        @app.get("/docs", include_in_schema=False)
        def interactive_documentation(request: Request) -> HTMLResponse:
            proxy_root = request.scope.get("root_path", "").rstrip("/")
            return get_swagger_ui_html(
                openapi_url=f"{proxy_root}{active_settings.api_v1_prefix}/openapi.json",
                title=f"{active_settings.app_name} — API testing",
                swagger_js_url="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui-bundle.js",
                swagger_css_url="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui.css",
                swagger_ui_parameters={
                    "withCredentials": True,
                    "persistAuthorization": False,
                    "validatorUrl": None,
                    "displayRequestDuration": True,
                },
            )

    app.dependency_overrides[get_settings] = lambda: active_settings
    app.state.settings = active_settings
    # Even an accidentally enabled flag cannot turn demo OTP into production authentication.
    mock_allowed = active_settings.profile_mock_otp_enabled and active_settings.environment in (
        AppEnvironment.LOCAL,
        AppEnvironment.TEST,
    )
    # Keep production fail-closed until the owner enables an approved template.
    # CI/test must never instantiate a live sender, even with ambient secrets.
    provider: OtpProvider | None = None
    if active_settings.kavenegar_otp_enabled:
        if (
            active_settings.environment is AppEnvironment.TEST
            or not active_settings.kavenegar_template_approved
            or not (active_settings.database_url_value or "").startswith("postgresql+psycopg://")
            or active_settings.kavenegar_api_key is None
            or active_settings.kavenegar_template is None
            or active_settings.otp_code_secret is None
        ):
            raise ValueError("OTP activation requires approved, complete server configuration.")
        import os

        if os.environ.get("CI", "").lower() in {"1", "true"} or os.environ.get("GITHUB_ACTIONS") == "true":
            raise ValueError("Live OTP is disabled in CI.")
        provider = KavenegarOtpProvider(
            active_settings.kavenegar_api_key.get_secret_value(),
            active_settings.kavenegar_template,
            active_settings.otp_code_secret.get_secret_value(),
            active_settings.kavenegar_timeout_seconds,
        )
    elif mock_allowed:
        provider = MockOtpProvider()
    app.state.account_access = AccountAccess(provider)
    # Customer/mock OTP cannot configure operator identity or role grants.
    # Internal use cases wire this deny-by-default boundary in US-10.T02.
    app.state.operations_authorizer = OperationsAuthorizer()
    app.state.logger = logger
    app.state.operational_metrics = OperationalMetrics(logger)
    app.state.database_engine = None
    app.state.database_session_factory = None
    app.state.questionnaire_reference_catalogue = None
    app.state.questionnaire_session_cache = None
    return app


app = create_app()
