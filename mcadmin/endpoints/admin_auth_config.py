import logging
import aiohttp_jinja2
from aiohttp import web
from mcadmin.utils.web import get_di
from mcadmin.utils.validate import require_roles, validate_request
from mcadmin.services.auth_config import AuthConfigService
from mcadmin.services.oidc import OIDCService
from mcadmin.services.users import UsersService
from mcadmin.schemas.auth_methods import UpdateAuthMethodsSchema
from mcadmin.schemas.oidc_providers import CreateOIDCProviderSchema, UpdateOIDCProviderSchema
from mcadmin.exceptions import NotFoundError, InvalidError, ConflictError

admin_auth_config_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)


@admin_auth_config_routes.get("/admin/authentication")
@require_roles(["admin"])
@aiohttp_jinja2.template("authentication.html")
async def authentication_template(request: web.Request):
    base_url: str = get_di(request).base_url
    data = {}

    data["uri_base"] = f"{request['proto']}://{request.host}{base_url}"

    return data


@admin_auth_config_routes.get("/api/admin/auth_config/methods")
@require_roles(["admin"])
async def admin_auth_methods_get(request: web.Request):
    auth_config_service: AuthConfigService = get_di(request).auth_config_service

    auth_methods = await auth_config_service.get_auth_methods()
    return web.json_response(auth_methods)


@admin_auth_config_routes.post("/api/admin/auth_config/methods")
@require_roles(["admin"])
@validate_request(UpdateAuthMethodsSchema)
async def admin_auth_methods_post(request: web.Request, body: UpdateAuthMethodsSchema):
    auth_config_service: AuthConfigService = get_di(request).auth_config_service
    users_service: UsersService = get_di(request).users_service

    auth_methods = body.auth_methods
    
    if not "oidc" in auth_methods and await users_service.get_user_identity():
        raise ConflictError("Cannot disable OIDC authentication while user identities are linked")

    await auth_config_service.update_auth_methods(auth_methods)

    logger.info(f"Authentication methods updated: {auth_methods}")
    return web.json_response({"status": "success", "message": "Authentication methods updated successfully"})


@admin_auth_config_routes.get("/api/admin/auth_config/oidc-providers")
@require_roles(["admin"])
async def admin_oidc_providers_get(request: web.Request):
    oidc_service: OIDCService = get_di(request).oidc_service

    oidc_providers = await oidc_service.list_oidc_providers()
    oidc_providers_list = []

    for s in oidc_providers:
        oidc_providers_list.append(
            {
                "id": s.id,
                "name": s.name,
                "default": s.default,
                "allow_registration": s.allow_registration,
                "auto_launch": s.auto_launch,
                "user_claim": s.user_claim,
                "created_at": str(s.created_at),
                "config": {k: v for k, v in s.config.items() if k != "client_secret"},
            }
        )

    return web.json_response(oidc_providers_list)


@admin_auth_config_routes.post("/api/admin/auth_config/oidc-providers")
@require_roles(["admin"])
@validate_request(CreateOIDCProviderSchema)
async def admin_oidc_providers_post(request: web.Request, body: CreateOIDCProviderSchema):
    oidc_service: OIDCService = get_di(request).oidc_service

    name = body.name
    default = body.default
    allow_registration = body.allow_registration
    auto_launch = body.auto_launch
    user_claim = body.user_claim or ""
    config = body.config.model_dump()

    if not await oidc_service.valid_issuer_url(config["issuer_url"]):
        raise InvalidError("Invalid issuer URL: it must match the issuer the provider reports, including any trailing slash")

    await oidc_service.create_oidc_provider(
        name=name,
        default=default,
        allow_registration=allow_registration,
        auto_launch=auto_launch,
        user_claim=user_claim,
        config=config
    )

    logger.info(f"OIDC provider created: {name}")
    return web.json_response({"status": "success", "message": "OIDC provider created successfully"})

@admin_auth_config_routes.post(r"/api/admin/auth_config/oidc-providers/{provider_id:\d+}")
@require_roles(["admin"])
@validate_request(UpdateOIDCProviderSchema)
async def admin_oidc_providers_update(request: web.Request, body: UpdateOIDCProviderSchema):
    oidc_service: OIDCService = get_di(request).oidc_service

    provider_id = int(request.match_info.get("provider_id", 0))

    name = body.name
    default = body.default
    allow_registration = body.allow_registration
    auto_launch = body.auto_launch
    user_claim = body.user_claim or ""
    config = body.config.model_dump()

    provider = await oidc_service.get_oidc_provider(id=provider_id)

    if not provider:
        raise NotFoundError("Provider not found")

    if not config["client_secret"]:
        config["client_secret"] = provider.config.get("client_secret", "")

    if not await oidc_service.valid_issuer_url(config["issuer_url"]):
        raise InvalidError("Invalid issuer URL: it must match the issuer the provider reports, including any trailing slash")

    await oidc_service.update_oidc_provider(
        provider,
        name=name,
        default=default,
        allow_registration=allow_registration,
        auto_launch=auto_launch,
        user_claim=user_claim,
        config=config
    )

    logger.info(f"OIDC provider updated: {name}")
    return web.json_response({"status": "success", "message": "OIDC provider updated successfully"})

@admin_auth_config_routes.delete(r"/api/admin/auth_config/oidc-providers/{provider_id:\d+}")
@require_roles(["admin"])
async def admin_oidc_providers_delete(request: web.Request):
    oidc_service: OIDCService = get_di(request).oidc_service
    users_service: UsersService = get_di(request).users_service

    provider_id = int(request.match_info.get("provider_id", 0))

    provider = await oidc_service.get_oidc_provider(id=provider_id)

    if not provider:
        raise NotFoundError("Provider not found")
    
    if await users_service.get_user_identity(provider_id=provider.id):
        raise ConflictError("Cannot delete provider with linked user identities")

    await oidc_service.delete_oidc_provider(provider)

    logger.info(f"OIDC provider deleted: {provider.name}")
    return web.json_response({"status": "success", "message": "OIDC provider deleted successfully"})
