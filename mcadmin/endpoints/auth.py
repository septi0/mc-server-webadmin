import logging
import aiohttp_jinja2
import secrets
from aiohttp import web
from aiohttp_session import get_session, new_session
from mcadmin.services.auth_config import AuthConfigService
from mcadmin.services.oidc import OIDCService
from mcadmin.services.sessions import SessionsService
from mcadmin.utils.url import sanitize_url_path
from mcadmin.utils.web import get_di
from mcadmin.utils.validate import validate_data, require_roles
from mcadmin.services.users import UsersService
from mcadmin.models.users import Users
from mcadmin.schemas.users import AuthSchema, CreatePasswordlessUserSchema, SetupSchema
from mcadmin.libraries.login_limiter import LoginLimiter

auth_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)


@auth_routes.get("/login")
@auth_routes.post("/login")
@require_roles(["guest"])
@aiohttp_jinja2.template("login.html")
async def login_template(request: web.Request):
    users_service: UsersService = get_di(request).users_service
    auth_config_service: AuthConfigService = get_di(request).auth_config_service
    oidc_service: OIDCService = get_di(request).oidc_service
    base_url: str = get_di(request).base_url
    get_data = request.query
    data = {}

    if not await users_service.has_users():
        raise web.HTTPFound(f"{base_url}setup")

    auth_methods = await auth_config_service.get_auth_methods()
    oidc_providers = await oidc_service.list_oidc_providers()

    local_login = auth_config_service.local_login_allowed(auth_methods, oidc_providers)
    oidc_login = auth_methods and "oidc" in auth_methods

    if oidc_login and oidc_providers:
        # search if any provider has auto_launch
        auto_launch_provider = next((p for p in oidc_providers if p.auto_launch), None)

        if auto_launch_provider and not get_data.get("direct"):
            raise web.HTTPFound(f"{base_url}login/oidc/{auto_launch_provider.id}")

    data["local_login"] = local_login
    data["oidc_login"] = oidc_login
    data["oidc_providers"] = oidc_providers if oidc_login else None

    if request.method == "GET":
        return data

    if not local_login:
        data["message"] = ("danger", "Local login is disabled. Please authenticate using OIDC.")
        return data

    post_data = await request.post()
    get_data = request.query

    username = str(post_data.get("username", ""))
    password = str(post_data.get("password", ""))
    next_url = sanitize_url_path(get_data.get("redirect", ""), fallback=f"{base_url}dashboard")

    user, error = await _check_local_credentials(request, username, password)

    if not user:
        data["message"] = ("danger", error)
        data["last_username"] = username
        return data

    await _start_user_session(request, user, auth_method="local")

    logger.info(f"New login for user '{username}' (ip: {request['real_ip']})")
    raise web.HTTPFound(next_url)


@auth_routes.get("/setup")
@auth_routes.post("/setup")
@aiohttp_jinja2.template("setup.html")
async def setup_template(request: web.Request):
    users_service: UsersService = get_di(request).users_service
    base_url: str = get_di(request).base_url
    data = {}

    if await users_service.has_users():
        raise web.HTTPFound(f"{base_url}login")

    if request.method == "GET":
        return data

    post_data = await request.post()

    username = str(post_data.get("username", ""))
    password = str(post_data.get("password", ""))
    password_confirm = str(post_data.get("password_confirm", ""))

    data["last_username"] = username

    try:
        validate_data(SetupSchema, {"username": username, "password": password, "password_confirm": password_confirm})
    except Exception as e:
        data["message"] = ("danger", str(e))
        return data

    user = await users_service.create_first_admin(username, password)

    if not user:
        raise web.HTTPFound(f"{base_url}login")

    await _start_user_session(request, user, auth_method="local")

    logger.info(f"Admin user '{username}' created from the setup page (ip: {request['real_ip']})")
    raise web.HTTPFound(f"{base_url}dashboard")


@auth_routes.get(r"/login/oidc/{provider_id:\d+}")
@require_roles(["guest"])
async def login_oidc_redirect(request: web.Request):
    auth_config_service: AuthConfigService = get_di(request).auth_config_service
    oidc_service: OIDCService = get_di(request).oidc_service
    base_url: str = get_di(request).base_url

    provider_id = request.match_info.get("provider_id", 0)
    auth_methods = await auth_config_service.get_auth_methods()
    oidc_login = auth_methods and "oidc" in auth_methods

    if not oidc_login:
        raise web.HTTPFound(f"{base_url}login")

    provider = await oidc_service.get_oidc_provider(id=provider_id)

    if not provider:
        raise web.HTTPNotFound()

    session = await get_session(request)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    redirect_uri = f"{request['proto']}://{request.host}{base_url}login/oidc/{provider_id}/callback"
    auth_url = await oidc_service.gen_oidc_authorization_url(provider.config, redirect_uri=redirect_uri, state=state, nonce=nonce)

    session["oidc_state"] = state
    session["oidc_nonce"] = nonce
    session["oidc_provider"] = provider.id

    logger.info(f"Redirecting user to OIDC provider '{provider.name}' authorization endpoint. Redirect uri: {redirect_uri}")

    raise web.HTTPFound(auth_url)


@auth_routes.get(r"/login/oidc/{provider_id:\d+}/callback")
@require_roles(["guest"])
async def login_oidc_callback(request: web.Request):
    oidc_service: OIDCService = get_di(request).oidc_service
    users_service: UsersService = get_di(request).users_service
    base_url: str = get_di(request).base_url

    provider_id = request.match_info.get("provider_id", 0)
    provider = await oidc_service.get_oidc_provider(id=provider_id)
    get_data = request.query

    if not provider:
        raise web.HTTPNotFound()

    session = await get_session(request)

    expected_state = session.get("oidc_state")
    expected_nonce = session.get("oidc_nonce", "")
    expected_provider = session.get("oidc_provider")
    received_state = get_data.get("state")

    if expected_state:
        session.pop("oidc_state")

    if expected_nonce:
        session.pop("oidc_nonce")

    if expected_provider != provider.id:
        logger.warning(f"Invalid provider parameter: {expected_provider} != {provider.id}")
        return web.Response(text="Invalid provider parameter", status=400)

    if not received_state or not expected_state or received_state != expected_state:
        logger.warning(f"Invalid state parameter: {received_state} != {expected_state}")
        return web.Response(text="Invalid state parameter", status=400)

    redirect_uri = f"{request['proto']}://{request.host}{base_url}login/oidc/{provider_id}/callback"

    try:
        token = await oidc_service.fetch_oidc_token(provider.config, response=str(request.url), redirect_uri=redirect_uri)
    except Exception as e:
        logger.exception(f"Error fetching OIDC token: {e}")
        return web.Response(text=f"Error fetching OIDC token: {e}", status=400)

    try:
        data = await oidc_service.validate_oidc_id_token(provider.config, token=token["id_token"], nonce=expected_nonce)
    except Exception as e:
        logger.exception(f"Error validating OIDC ID token: {e}")
        return web.Response(text=f"Error validating OIDC ID token", status=400)

    oidc_sub = data.get("sub", "")
    oidc_username = data.get(provider.user_claim or "preferred_username", "")

    user = await users_service.get_user_by_identity(provider, oidc_sub)

    if not user:
        session["link_account_sub"] = oidc_sub
        session["link_account_username"] = oidc_username

        raise web.HTTPFound(f"{base_url}login/link_account")

    await _start_user_session(request, user, auth_method="oidc")

    logger.info(f"New login via {provider.name} for user '{user.username}' (ip: {request['real_ip']})")
    raise web.HTTPFound(f"{base_url}dashboard")

@auth_routes.get("/login/link_account")
@auth_routes.post("/login/link_account")
@require_roles(["guest"])
@aiohttp_jinja2.template("link_account.html")
async def link_account_template(request: web.Request):
    auth_config_service: AuthConfigService = get_di(request).auth_config_service
    oidc_service: OIDCService = get_di(request).oidc_service
    users_service: UsersService = get_di(request).users_service
    base_url: str = get_di(request).base_url
    session = await get_session(request)
    data = {}

    provider_id = session.get("oidc_provider")
    oidc_sub = session.get("link_account_sub")
    suggested_username = session.get("link_account_username")

    data["suggested_username"] = suggested_username

    # only reachable after a completed IdP login
    if not provider_id or not oidc_sub:
        raise web.HTTPNotFound()

    provider = await oidc_service.get_oidc_provider(id=provider_id)

    if not provider:
        raise web.HTTPNotFound()

    data["provider"] = provider

    auth_methods = await auth_config_service.get_auth_methods()
    oidc_providers = await oidc_service.list_oidc_providers()

    allow_registration = provider.allow_registration
    allow_link_account = auth_config_service.local_login_allowed(auth_methods, oidc_providers)

    data["allow_registration"] = allow_registration
    data["allow_link_account"] = allow_link_account
    data['active_tab'] = 'register' if allow_registration else 'link_account'

    if not allow_registration and not allow_link_account:
        data["message"] = ("danger", "Registration and linking accounts are both disabled by administrator.")
        return data

    if request.method == "GET":
        return data

    post_data = await request.post()
    action = str(post_data.get("action", ""))

    if action == "register":
        if not allow_registration:
            data["message"] = ("danger", "Registration is disabled. Please contact your administrator.")
            return data

        username = str(post_data.get("username", ""))
        role = "user"

        try:
            validate_data(CreatePasswordlessUserSchema, {"username": username, "role": role})
        except Exception as e:
            data["message"] = ("danger", str(e))
            return data

        if await users_service.get_user(username=username):
            data["message"] = ("danger", "User already exists. Please choose a different username or link your account.")
            return data

        try:
            user = await users_service.create_user(username=username, password="", role=role)
            await users_service.add_user_identity(user, provider, oidc_sub)
        except Exception as e:
            logger.exception(f"Error creating user during OIDC registration: {e}")
            data["message"] = ("danger", "Error creating user. Please try again later.")
            return data
    elif action == "link_account":
        if not allow_link_account:
            data["message"] = ("danger", "Linking accounts is disabled. Please contact your administrator.")
            return data

        username = str(post_data.get("username", ""))
        password = str(post_data.get("password", ""))

        user, error = await _check_local_credentials(request, username, password)

        if not user:
            data["message"] = ("danger", error)
            return data

        try:
            await users_service.add_user_identity(user, provider, oidc_sub)
        except Exception as e:
            logger.exception(f"Error linking user account during OIDC login: {e}")
            data["message"] = ("danger", "Error linking user account. Please try again later.")
            return data
    else:
        data["message"] = ("danger", "Invalid action.")
        return data

    await _start_user_session(request, user, auth_method="oidc")

    logger.info(f"New user '{username}' registered via {provider.name} (ip: {request['real_ip']})")
    raise web.HTTPFound(f"{base_url}dashboard")


@auth_routes.get("/logout")
@require_roles(["user", "admin"])
async def logout(request: web.Request):
    oidc_service: OIDCService = get_di(request).oidc_service
    session = await get_session(request)
    base_url: str = get_di(request).base_url
    redirect_location = f"{base_url}login"
    auth_method = session.get("auth_method")
    provider_id = session.get("oidc_provider")

    # end the local session first, the provider's logout page is best effort
    session.invalidate()

    logger.info(f"User '{request['auth_username']}' logged out")

    if auth_method == "oidc":
        try:
            provider = await oidc_service.get_oidc_provider(id=provider_id)

            if provider:
                redirect_location = await oidc_service.get_oidc_provider_logout_endpoint(provider.config) or redirect_location
        except Exception as e:
            logger.warning(f"Could not get the OIDC provider's logout endpoint ({e})")

    raise web.HTTPFound(redirect_location)


@auth_routes.post(r"/logout/oidc/{provider_id:\d+}/backchannel")
async def logout_oidc_backchannel(request: web.Request):
    oidc_service: OIDCService = get_di(request).oidc_service
    users_service: UsersService = get_di(request).users_service
    sessions_service: SessionsService = get_di(request).sessions_service
    provider_id = request.match_info["provider_id"]

    provider = await oidc_service.get_oidc_provider(id=provider_id)

    if not provider:
        return web.Response(status=200)

    post_data = await request.post()

    logout_token = str(post_data.get("logout_token", ""))

    try:
        data = await oidc_service.validate_oidc_logout_token(provider.config, token=logout_token)
    except Exception as e:
        logger.exception(f"Error validating OIDC logout token: {e}")
        return web.Response(text=f"Error validating OIDC logout token", status=400)
    
    oidc_sub = data.get("sub", "")
    user = await users_service.get_user_by_identity(provider, oidc_sub)

    if not user:
        logger.warning(f"OIDC logout token received for unknown user (sub: {oidc_sub})")
        return web.Response(status=200)

    try:
        await sessions_service.delete_all_user_sessions(user.id)
    except Exception as e:
        logger.exception(f"Error invalidating user sessions: {e}")
        return web.Response(status=200)
    
    logger.info(f"All sessions invalidated for user '{user.username}' via OIDC backchannel logout")
    return web.Response(status=200)


async def _check_local_credentials(request: web.Request, username: str, password: str) -> tuple[Users | None, str]:
    """Check a local username and password, returning the user or the error to show"""
    users_service: UsersService = get_di(request).users_service
    login_limiter: LoginLimiter = get_di(request).login_limiter
    ip = str(request["real_ip"])

    if not login_limiter.reserve(ip):
        logger.warning(f"Too many failed login attempts (ip: {ip})")
        return None, "Too many failed login attempts. Try again later."

    try:
        validate_data(AuthSchema, {"username": username, "password": password})
    except Exception as e:
        return None, str(e)

    user = await users_service.check_password(username, password)

    if not user:
        logger.warning(f"Failed login attempt for user '{username}' (ip: {ip})")
        return None, "Invalid credentials"

    login_limiter.clear(ip)
    return user, ""


async def _start_user_session(request: web.Request, user, *, auth_method: str) -> None:
    sessions_service: SessionsService = get_di(request).sessions_service

    # a fresh session (new token) on every login, keeping the provider needed for logout
    old_session = await get_session(request)
    oidc_provider = old_session.get("oidc_provider")

    if old_session.identity:
        await sessions_service.delete_session(str(old_session.identity))

    session = await new_session(request)
    session["user_id"] = user.id
    session["auth_method"] = auth_method

    if oidc_provider:
        session["oidc_provider"] = oidc_provider
