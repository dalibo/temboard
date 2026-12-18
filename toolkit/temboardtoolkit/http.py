import http.client
import io
import json
import logging
import ssl
from datetime import datetime, timezone
from time import time
from urllib.error import HTTPError

from .errors import TemboardError
from .log import LastnameFilter
from .utils import ensure_bytes

logger = logging.getLogger(LastnameFilter.root + ".http")


class TemboardHTTPError(TemboardError):
    def __init__(self, response):
        self.response = response
        self._message = None
        super().__init__(response.status, self.message)

    @property
    def message(self):
        if not self._message:
            try:
                json = self.response.json()
                self._message = json["error"]
            except Exception:
                self._message = self.response.reason
        return self._message

    def __str__(self):
        return f"{self.response.status}: {self.message}"

    def __repr__(self):
        return f"<{self.__class__.__name__} {self}>"


class TemboardClient:
    Error = TemboardHTTPError

    log_headers = False

    @classmethod
    def factory(cls, config, host, port, scheme="https"):
        return cls(
            host, port, scheme=scheme, ca_cert_file=config.temboard.ssl_ca_cert_file
        )

    def __init__(self, host, port, ca_cert_file=None, scheme="https"):
        """If ca_cert_file is None, HTTPS connection is unverified."""
        self.scheme = scheme
        self.host = host
        self.port = port
        self.ca_cert_file = ca_cert_file
        self._ssl_context = None
        self._cookies = {}

    def __repr__(self):
        return "<{} {}://{}:{} {}>".format(
            self.__class__.__name__,
            self.scheme,
            self.host,
            self.port,
            "verified" if self.ca_cert_file else "unverified",
        )

    @property
    def ssl_context(self):
        if self._ssl_context is None:
            self._ssl_context = ssl.create_default_context(cafile=self.ca_cert_file)
            if self.ca_cert_file:
                self._ssl_context.verify_mode = ssl.CERT_REQUIRED
            else:
                self._ssl_context.check_hostname = False
                self._ssl_context.verify_mode = ssl.CERT_NONE
        return self._ssl_context

    def request(self, method, path, headers=None, body=None):
        hostport = f"{self.host}:{self.port}"
        fullurl = f"{self.scheme}://{hostport}{path}"

        logger.debug("Requesting %s %s.", method, fullurl)

        headers = headers or {}
        if self._cookies:
            headers.setdefault("Cookie", "; ".join(self._cookies.values()))

        if body:
            headers["Content-Type"] = "application/json"

        if hasattr(body, "pop"):  # list or dict
            body = json.dumps(body)

        if body is not None:
            body = ensure_bytes(body)

        if "https" == self.scheme:
            conn = http.client.HTTPSConnection(
                self.host, self.port, context=self.ssl_context, timeout=30
            )
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=30)
        conn.response_class = TemboardResponse

        if self.log_headers:
            for name, value in sorted(headers.items()):
                logger.debug(">>> %s: %s", name, value)

        start_time = time()
        try:
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            # Read the whole body now to release the socket right away.
            # Otherwise, the socket is closed only when the caller reads
            # the response to EOF or on garbage collection, leaving
            # sockets in CLOSE-WAIT state once the peer closes.
            response.preload()
        finally:
            conn.close()
        duration = time() - start_time
        response.path = path

        if self.log_headers:
            for name, value in sorted(response.headers.items()):
                logger.debug("<<< %s: %s", name, value)

        for cookie in response.headers.get_all("set-cookie", []):
            # Keep only the name and value, and only the latest value of a
            # cookie, as a browser would.
            pair = cookie.split(";", 1)[0].strip()
            name = pair.split("=", 1)[0]
            logger.debug("Registering cookie %.16s... in session.", pair)
            self._cookies[name] = pair

        logger.debug("Response from %s in %.3fs: %s.", hostport, duration, response)

        return response

    def get(self, path, headers=None):
        return self.request("GET", path, headers)

    def post(self, path, body, headers=None):
        return self.request("POST", path, headers, body)


class TemboardResponse(http.client.HTTPResponse):
    # Extensions to HTTPResponse, inspired by httpx

    _content = None

    def preload(self):
        self._content = io.BytesIO(super().read())

    def read(self, amt=None):
        if self._content is None:
            return super().read(amt)
        return self._content.read(amt)

    def __str__(self):
        return f"{self.status} {self.reason}"

    def __repr__(self):
        return "<{} {} {} -> {} {} {}>".format(
            self.__class__.__name__,
            self._method,
            self.path,
            self.status,
            self.reason,
            "closed" if self.isclosed() else "opened",
        )

    def raise_for_status(self):
        if self.status >= 400:
            raise TemboardHTTPError(self)
        elif self.status >= 300:
            raise HTTPError(self.status, self.reason)

    def json(self):
        return json.loads(self.read().decode("utf-8"))


def format_date(date=None):
    if not date:
        date = datetime.utcnow()
        date = date.replace(tzinfo=timezone.utc)
    if date.tzinfo is None:
        raise Exception("Refusing to format naïve datetime.")
    if date.tzinfo is not timezone.utc:
        date = date.astimezone(timezone.utc)
    return date.strftime("%Y%m%dT%H%M%SZ")
