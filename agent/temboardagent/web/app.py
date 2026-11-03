import contextlib
import functools
import inspect
import json
import logging
from datetime import timedelta

from bottle import (
    Bottle,
    HTTPError,
    HTTPResponse,
    Response,
    default_app,
    request,
    response,
)
from temboardtoolkit.errors import TemboardError
from temboardtoolkit.http import format_date
from temboardtoolkit.signing import InvalidSignature, canonicalize_request, verify_v1
from temboardtoolkit.utils import JSONEncoder, utcnow

from .. import notification

logger = logging.getLogger(__name__)


def create_app(temboard):
    Response.default_content_type = "text/plain"
    app = CustomBottle(autojson=False)
    app.temboard = temboard
    app.add_hook("before_request", before_request_log)
    app.uninstall(True)
    # First declared, first executed.
    app.install(JSONPlugin())
    app.install(SignaturePlugin())
    app.install(PostgresPlugin())
    return app


class CustomBottle(Bottle):
    def default_error_handler(self, res):
        # Skip HTML template.

        headers = response.headers.dict.copy()
        headers["Content-Type"] = "application/json"

        # res.exception is set by the bottle's catchall
        if res.exception:
            logger.exception("Unhandled error:", exc_info=res.exception)
        if isinstance(res.body, str):
            res.body = {"error": res.body}
        return HTTPResponse(json.dumps(res.body), res.status, headers=headers)

    def mount(self, prefix, app, **options):
        for plugin in self.plugins:
            app.install(plugin)
        return super().mount(prefix, app, **options)

    def push_audit_notification(self, message):
        n = notification.Notification(request.username, message)
        # push() already logs SQLite traceback.
        with contextlib.suppress(notification.NotificationError):
            notification.NotificationMgmt.push(self.temboard.config, n)


def before_request_log():
    logger.debug("New web request: %s %s", request.method, request.path)


class PostgresPlugin:
    def __init__(self):
        self._pool = None
        self._dbpool = None

    @property
    def dbpool(self):
        if not self._dbpool:
            self._dbpool = default_app().temboard.postgres.dbpool()
        return self._dbpool

    @property
    def pool(self):
        if not self._pool:
            self._pool = default_app().temboard.postgres.pool()
        return self._pool

    def apply(self, callback, route):
        wanted = self.wants_postgres(callback)
        if not wanted:
            return callback

        @functools.wraps(callback)
        def wrapper(*a, **kw):
            if "pgpool" in wanted:
                # dbpool is not threadsafe! But wsgiref simple server is
                # not threaded.
                kw["pgpool"] = self.dbpool

            # Assume callbacks idempotence.
            for attempt in self.pool.auto_reconnect():
                with attempt() as conn:
                    if "pgconn" in wanted:
                        kw["pgconn"] = conn

                    return callback(*a, **kw)

                if attempt.retry:
                    # Propagate connection lost to dbpool.
                    self.dbpool.closeall()

        return wrapper

    def wants_postgres(self, callback):
        argspec = inspect.getfullargspec(callback)
        return [a for a in argspec.args if a in ("pgconn", "pgpool")]


class JSONPlugin:
    # Bottle jsonify only dict. JSON Array was a security issue for some
    # browser.
    def apply(self, callback, route):
        @functools.wraps(callback)
        def wrapper(*a, **kw):
            res = callback(*a, **kw)
            body = res.body if isinstance(res, HTTPResponse) else res

            if not isinstance(body, (dict, list)):
                return res

            body = json.dumps(body, cls=JSONEncoder)
            if not isinstance(res, HTTPResponse):
                res = response.copy(cls=HTTPResponse)
            res.body = body

            res.headers["Content-Type"] = "application/json"

            return res

        return wrapper


class SignaturePlugin:
    name = "signature"

    def setup(self, app):
        self.app = app

    def apply(self, callback, route):
        @functools.wraps(callback)
        def wrapper(*a, **kw):
            request.username = self.authenticate()
            return callback(*a, **kw)

        return wrapper

    def authenticate(self):
        app = default_app().temboard

        date = request.headers.get("x-temboard-date")
        if not date:
            raise HTTPError(400, "Missing X-TemBoard-Date header.")

        oldest_date = format_date(utcnow() - timedelta(hours=2))
        if date < oldest_date:
            raise HTTPError(400, "Request older than 2 hours.")

        signature = request.headers.get("x-temboard-signature")
        if not signature:
            raise HTTPError(400, "Missing X-TemBoard-Signature header.")
        version, _, signature = signature.partition(":")
        if "v1" != version:
            raise HTTPError(400, "Unsupported signature format")

        if not signature:
            raise HTTPError(400, "Malformed signature")

        path = request.environ["RAW_PATH_INFO"]

        if request.environ["QUERY_STRING"]:
            path = path + "?" + request.environ["QUERY_STRING"]

        clienthost = request.headers.get("Host")
        request.environ["HTTP_HOST"] = app.config.temboard.external_netloc
        try:
            canonical_request = canonicalize_request(
                request.method, path, request.headers, request.body.read()
            )
        except TemboardError as e:
            raise HTTPError(400, str(e))

        try:
            verify_v1(app.config.signing_key, signature, canonical_request)
        except InvalidSignature:
            if clienthost != request.environ.get("HTTP_HOST"):
                logger.error(
                    "Request Host mismatch. expected=%s received=%s",
                    request.environ.get("HTTP_HOST"),
                    clienthost,
                )
                raise HTTPError(400, "Host mismatch")

            raise HTTPError(403, "Invalid signature")

        user = request.headers.get("x-temboard-user")
        if not user:
            raise HTTPError(400, "Missing username")

        return user
