import contextlib
import csv
import functools
import json
import logging
import os
from datetime import timedelta
from io import StringIO
from ipaddress import ip_address, ip_network
from urllib.parse import urlparse

import jinja2
from cachelib import FileSystemCache
from cachelib.simple import SimpleCache
from flask import (
    Blueprint,
    Flask,
    Response,
    abort,
    current_app,
    g,
    jsonify,
    make_response,
    render_template,
    request,
)
from flask import session as flask_session
from flask.globals import app_ctx
from flask_session import Session as FlaskSession
from temboardtoolkit.utils import utcnow
from werkzeug.exceptions import HTTPException

from ..acl import ACLResult, expand_actions
from ..agentclient import TemboardAgentClient
from ..application import get_instance
from ..model import Session
from ..model.orm import ACLRule, Anonymous, ApiKey, Role, StubRole
from .tornado import serialize_querystring
from .vitejs import ViteJSExtension

logger = logging.getLogger(__name__)


class InstanceProxyBlueprint(Blueprint):
    # Pass-through implementation for /proxy/address/port/…
    def generic_proxy(self, url, method="GET", plugin=None):
        # Register an unique endpoint name for each proxy.
        # Without this, every generic proxy routes would share the same
        # endpoint, leading to :
        # View function mapping is overwriting an existing endpoint
        endpoint = f"generic_instance_proxy_{url.replace('/', '_')}_{method}"

        @self.route(url, methods=[method], endpoint=endpoint)
        def generic_instance_proxy(**_):
            # Skip the first three segments proxy/adress/port
            *_, path = request.path.split("/", 4)
            path = f"/{path}"

            response = current_app.instance.request(
                path,
                method=method,
                body=request.get_json() if method == "POST" else None,
                query=request.args.to_dict(),
            )
            return jsonify(response.json())

        setattr(generic_instance_proxy, "__plugin_name", plugin)
        return generic_instance_proxy


# InstanceMiddleware extension controls request context for the following
# blueprint routes.
instance_proxy = InstanceProxyBlueprint(
    "instance_proxy", __name__, url_prefix="/proxy/<address>/<port>"
)

instance_routes = Blueprint(
    "instance_routes", __name__, url_prefix="/server/<address>/<port>"
)


def create_app(temboard_app):
    app = Flask("temboardui")
    app.start_time = utcnow()
    app.config["DEBUG"] = app.config["TESTING"] = "DEBUG" in os.environ
    app.temboard = temboard_app
    app.static_folder = "static/dist"
    app.static_url_path = "/static"
    app.template_folder = "templates"
    app.jinja_env.undefined = jinja2.StrictUndefined
    app.jinja_env.trim_blocks = True
    SQLAlchemy(app)
    APIKeyMiddleware(app)
    UserMiddleware(app)
    AuthMiddleware(app)
    app.register_error_handler(Exception, error_handler)

    # unsafe-eval is for jquery. unsafe-inline because we have
    # script tags in templates.
    csp = "default-src 'self' 'unsafe-inline' 'unsafe-eval' data:"
    if "VITEJS" in os.environ:
        csp += " localhost:5173 ws:"

    @app.after_request
    def add_csp(resp):
        resp.headers["Content-Security-Policy"] = csp
        return resp

    ViteJSExtension(app)
    # finalize_app() must be called before serving, to enable configured
    # blueprints.
    return app


def finalize_app():
    # Configure Flask app after configuration is loaded.
    app = current_app
    app.secret_key = app.temboard.config.temboard.cookie_secret

    # Prevent reading Host from request when generating an external URL.
    u = urlparse(app.temboard.config.temboard.external_url)
    app.config["PREFERRED_URL_SCHEME"] = u.scheme
    app.config["SERVER_NAME"] = u.netloc
    app.config["APPLICATION_ROOT"] = u.path or "/"
    # The app context pushed in __main__ was created before SERVER_NAME was
    # known, hence without URL adapter. Refresh it so that url_for() works
    # outside requests, e.g. in background workers.
    app_ctx.url_adapter = app.create_url_adapter(None)

    # This middleware registers instance_proxy blueprint, loads g.instance
    # object and provides helpers in app.instance. instance is loaded only for
    # instance_proxy blueprint. instance_proxy must be registered after plugins
    # loading.
    InstanceMiddleware(app)

    if current_app.temboard.debug:
        # Use file-based session storage in dev mode to avoid losing sessions
        # on server restart.
        session_cachelib = FileSystemCache(
            cache_dir=app.temboard.config.temboard.home + "/flask_sessions",
            threshold=500,
        )
    else:
        session_cachelib = SimpleCache(threshold=500)

    # Configure cookie name and secure flag based on SSL configuration.
    if current_app.temboard.config.temboard.ssl_cert_file:
        cookie_name = "__Host-Http-temboard"  # https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cookies#cookie_prefixes
        cookie_secure = True
    else:
        cookie_name = "temboard"
        cookie_secure = False

    app.config.update(
        PERMANENT_SESSION_LIFETIME=timedelta(
            seconds=app.temboard.config.temboard.cookie_timeout
        ),
        SECRET_KEY=app.temboard.config.temboard.cookie_secret,
        SESSION_CACHELIB=session_cachelib,
        SESSION_COOKIE_NAME=cookie_name,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=cookie_secure,
        SESSION_SERIALIZATION_FORMAT="json",
        SESSION_TYPE="cachelib",
    )
    FlaskSession(app)
    configure_smtp(app.temboard.config)
    return app


def configure_smtp(config):
    # Handle legacy configuration for smtp (ie. copy smtp related parameters from
    # notifications to smtp section).
    if config.notifications.smtp_host and config.smtp.host:
        raise ValueError("Invalid configuration: smtp is configured twice")

    if config.notifications.smtp_host:
        config.smtp.host = config.notifications.smtp_host
        config.smtp.port = config.notifications.smtp_port
        config.smtp.tls = config.notifications.smtp_tls
        config.smtp.login = config.notifications.smtp_login
        config.smtp.password = config.notifications.smtp_password
        config.smtp.from_addr = config.notifications.smtp_from_addr


def error_handler(e):
    status_code = e.code if isinstance(e, HTTPException) else None

    error = str(e) or repr(e)
    if hasattr(e, "description"):  # From Flask HTTPException.
        error = e.description

    if status_code is None:
        logger.exception("Unhandled error:")
        status_code = 500
        if current_app.temboard.debug:
            error = "Internal temBoard error. Retry later or contact administrator."
    elif status_code < 500:
        logger.warning("User error: %s", error)
    else:
        logger.error("Fatal error: %s", error)

    if request.path.endswith(".csv"):
        return "", status_code
    elif is_json(request.path):
        response = jsonify(error=error)
        response.status_code = status_code
        return response

    template_vars = {}
    if hasattr(g, "instance"):
        template_vars["instance"] = g.instance
    if status_code in (401, 403, 404):
        template = f"{status_code}.html"
    else:
        template = "error.html"

    return (
        render_template(template, message=error, code=status_code, **template_vars),
        status_code,
    )


def is_json(path):
    return (
        path.startswith("/json") or path.startswith("/proxy") or path.endswith(".json")
    )


class SQLAlchemy:
    # Flask extension to manage a SQLAlchemy session per request.
    def __init__(self, app=None):
        self.app = app
        if app:
            self.init_app(app)

    def init_app(self, app):
        app.db = self
        app.before_request(self.before)
        app.teardown_request(self.teardown)

    def before(self):
        g.db_session = Session()

    def teardown(self, error):
        # Expunge objects to implement expire_on_rollback=False.
        # This allow templates to reuse request.instance object and joined object
        # without triggering lazy load.
        g.db_session.expunge_all()
        g.db_session.close()
        del g.db_session


class APIKeyMiddleware:
    # Flask extension validating API key header

    def __init__(self, app):
        self.app = app
        if app:
            self.init_app(app)

    def init_app(self, app):
        app.apikey = self
        app.before_request(self.before)

    def before(self):
        g.apikey = None

        if "Authorization" not in request.headers:
            return

        remote_addr = ip_address(request.remote_addr)
        if not any(
            remote_addr in ip_network(cidr)
            for cidr in self.app.temboard.config.auth.allowed_ip
        ):
            logger.debug("Authorization ignored for IP %s.", remote_addr)
            return

        try:
            scheme, secret = request.headers["Authorization"].split(None, 1)
        except TypeError:
            abort(400, "Malformed Authorization header")

        if scheme != "Bearer":
            logger.debug("Ignoring Authorization scheme %s.", scheme)
            return

        key = ApiKey.select_secret(secret).with_session(g.db_session).scalar()
        if not key:
            abort(403, "Unknown API Key.")

        if key.expired:
            abort(403, "Expired API key.")

        logger.debug("Accepted API key from HTTP Header, client IP %s.", remote_addr)
        g.apikey = key


class AuthMiddleware:
    # Flask extension enforcing authentication

    def __init__(self, app=None):
        self.app = app
        if app:
            self.init_app(app)

    def init_app(self, app):
        app.user = self
        app.before_request(self.before)
        app.after_request(self.after)

        @app.context_processor
        def inject_user():
            return dict(role=g.current_user)

    def before(self):
        if request.url_rule and request.url_rule.rule.startswith("/static"):
            # Skip Auth for static files.
            return

        func = self.app.view_functions.get(request.endpoint)
        if not func:
            abort(404)

        if getattr(func, "__uses_acl", False):
            # Route has been marked as ACL migrated, skip further auth checks.
            return

        apikey_allowed = getattr(func, "__apikey_allowed", False)
        if apikey_allowed and g.apikey:
            logger.debug("Endpoint authorized by API key.")
            return

        if isinstance(g.current_user, Anonymous):
            logger.debug("Refusing anonymous access.")
            abort(401)

        admin_required = getattr(func, "__admin_required", False)
        if admin_required and not g.current_user.is_admin:
            logger.debug("Refusing access to non-admin user.")
            abort(403)

    def after(self, response):
        # Skip ACL check for common error responses.
        if response.status_code >= 400:
            return response
        func = self.app.view_functions.get(request.endpoint)
        uses_acl = getattr(func, "__uses_acl", False)
        acl_checked = getattr(g, "acl_checked", False)
        if uses_acl and not acl_checked:
            raise RuntimeError(
                "ACL migrated route was not checked for ACL. %s" % request.endpoint
            )
        return response


class UserMiddleware:
    # Flask extension to load current user.

    def __init__(self, app=None):
        self.app = app
        if app:
            self.init_app(app)

    def init_app(self, app):
        app.user = self
        app.before_request(self.before)

    def before(self):
        g.current_user = Anonymous()
        username = flask_session.get("username", None)
        if username:
            if role := (
                Role.get_active(username).with_session(g.db_session).one_or_none()
            ):
                g.current_user = role
            else:
                logger.error("No active role found for username: %s", username)
        if getattr(g, "apikey", None):
            g.current_user = StubRole("temboard")


class InstanceMiddleware:
    # Flask extension providing instance helpers to view, setting up
    # instance_proxy middleware. Must be initialize once instance_proxy has its
    # routes.

    # Instance routes that don't belong to any plugin
    CORE_ENDPOINTS = frozenset(
        {"instance_routes.notifications", "instance_routes.instance_about"}
    )

    def __init__(self, app=None):
        self.app = app
        if app:
            self.init_app(app)

    def init_app(self, app):
        app.instance = self
        app.register_blueprint(instance_proxy)
        app.register_blueprint(instance_routes)
        brf = app.before_request_funcs
        brf[instance_proxy.name] = [self.load_instance_before_request]
        brf[instance_routes.name] = [self.load_instance_before_request]
        self.assert_plugins_declared(app)

        @app.teardown_request
        def teardown_instance(*_):
            if hasattr(g, "instance"):
                delattr(g, "instance")

        @app.context_processor
        def context_processor():
            if not hasattr(g, "instance"):
                return {}
            return dict(instance=g.instance)

    def assert_plugins_declared(self, app):
        # Any instance route should declare its plugin, except routes that don't belong
        # to any plugin (see CORE_ENDPOINTS).
        undeclared = sorted(
            endpoint
            for endpoint, func in app.view_functions.items()
            if endpoint.split(".")[0] in (instance_proxy.name, instance_routes.name)
            and endpoint not in self.CORE_ENDPOINTS
            and getattr(func, "__plugin_name", None) is None
        )
        if undeclared:
            raise RuntimeError(
                "Per-instance routes with no declared plugin: %s"
                % ", ".join(undeclared)
            )

    def load_instance_before_request(self):
        address = request.view_args.pop("address")
        port = request.view_args.pop("port")

        g.instance = get_instance(g.db_session, address, port)
        if not g.instance:
            abort(404)

        func = self.app.view_functions.get(request.endpoint)
        if not getattr(func, "__uses_acl", False):
            # Route is not marked as ACL migrated.
            apikey_allowed = g.apikey and getattr(func, "__apikey_allowed", False)
            user_allowed = (
                g.current_user
                and g.db_session.execute(
                    g.instance.has_dba(g.current_user.role_name)
                ).scalar()
            )
            if not apikey_allowed and not user_allowed:
                abort(403)

        plugin_name = getattr(func, "__plugin_name", None)
        if plugin_name is not None:
            self.check_active_plugin(plugin_name)
        elif request.endpoint not in self.CORE_ENDPOINTS:
            logger.error("Endpoint %s declares no plugin.", request.endpoint)
            abort(500)

        g.instance.status = None
        prefix = current_app.blueprints[request.blueprint].url_prefix
        request.instance_path = request.url_rule.rule.replace(prefix, "")

    def fetch_status(self):
        try:
            data = json.load(self.request("/status"))
        except Exception as e:
            # agent is unreachable we forge a status response
            logger.error("Failed to fetch status: %s", e)
            data = {
                "temboard": {"status": "unreachable"},
                "postgres": {"status": "unreachable", "pending_restart": False},
                "system": {"status": "unreachable"},
            }
        g.instance.status = data

    def client(self):
        return TemboardAgentClient.factory(
            current_app.temboard.config,
            g.instance.agent_address,
            g.instance.agent_port,
            g.current_user.role_name,
        )

    def request(self, path, method="GET", query=None, body=None):
        client = self.client()

        pathinfo = path
        if query:
            pathinfo += "?" + serialize_querystring(query)

        try:
            response = client.request(method=method, path=pathinfo, body=body)
            response.raise_for_status()
        except ConnectionError as e:
            abort(500, str(e))
        except TemboardAgentClient.Error as e:
            abort(e.response.status, e.message)
        except Exception as e:
            logger.error("Proxied request failed: %s", e)
            abort(500)
        else:
            return response

    def proxy(self):
        # Translate current Flask request to instance agent, translate the
        # response to a Flask response ready for return.
        agent_response = self.request(path=request.instance_path, method=request.method)
        response = make_response(agent_response.read())
        h = "Content-Type"
        response.headers[h] = agent_response.headers[h]
        return response

    def check_active_plugin(self, name):
        """
        Ensure that the plugin is active for given instance
        """
        if name not in [p.plugin_name for p in g.instance.plugins]:
            raise abort(403, "Plugin %s not activated." % name)


def apikey_allowed(func):
    # Decorator allowing a route by apikey auth
    func.__apikey_allowed = True
    return func


def admin_required(func):
    # Similar to flask_security.roles_required, but limited to admin role.
    func.__admin_required = True
    return func


def plugin_name(name):
    # Decorator recording which plugin a view belongs to.
    def decorator(func):
        func.__plugin_name = name
        return func

    return decorator


def check_acl():
    """
    Checking if the current user is authorized to access route.
    """
    g.acl_checked = True
    role = g.current_user.trn
    roles = [str(trn) for trn in g.current_user.role_trns]

    if hasattr(g, "instance") and g.instance is not None:
        resource = str(g.instance.trn)
        resources = [str(trn) for trn in g.instance.resource_trns]
    else:
        resource = "*"
        resources = ["*"]
    authorized_action = f"{request.method}:{request.url_rule.rule}"
    rules = (
        ACLRule.match(roles, expand_actions(authorized_action), resources)
        .with_session(g.db_session)
        .all()
    )
    denies = [s for s in rules if s.deny]

    if denies:
        result = ACLResult(role, authorized_action, resource, "denied", rules)
    elif not rules:
        result = ACLResult(role, authorized_action, resource, "implicitDeny")
    else:
        result = ACLResult(role, authorized_action, resource, rules=rules)
    result.raise_for_decision()


def uses_acl(func):
    # Decorator marking a route as ACL checked.
    func.__uses_acl = True
    return func


def transaction(func):
    # Flask is not reliable for catching exception in extension.
    # Instead, use an explicit decorator to deduplicate transaction handling.
    # Use this in routes modifying database.
    @functools.wraps(func)
    def autocommit_wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception:
            g.db_session.rollback()
            raise
        finally:
            g.db_session.commit()

    return autocommit_wrapper


@contextlib.contextmanager
def validating():
    # Translate ValueError to HTTP 400 Bad Request
    try:
        yield
    except ValueError as e:
        raise abort(400, str(e))


def csvify(data, status_code=200):
    if isinstance(data, list):
        fo = StringIO()
        writer = csv.writer(fo)
        for row in data:
            writer.writerow(row)
        data = fo.getvalue()
    elif not isinstance(data, (str, bytes)):
        raise ValueError("Malformed CSV data")
    return Response(data, status=status_code, headers={"Content-Type": "text/csv"})
