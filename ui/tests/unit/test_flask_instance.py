from types import SimpleNamespace

import pytest
from flask import Flask, g
from temboardui.web import flask as web_flask
from werkzeug.exceptions import HTTPException


class FakeInstance:
    def __init__(self, plugins):
        self.plugins = plugins
        self.status = None

    def has_dba(self, role):
        return object()


class FakePlugin:
    def __init__(self, plugin_name):
        self.plugin_name = plugin_name


class FakeUser:
    role_name = "admin"


class FakeDatabaseSession:
    def execute(self, *_):
        return self

    def scalar(self):
        return True


def test_per_instance_route_must_declare_plugin():
    app = Flask(__name__)

    @app.route("/server/<address>/<port>/feature", endpoint="instance_routes.feature")
    def feature(address, port):
        return "ok"

    with pytest.raises(RuntimeError, match="instance_routes.feature"):
        web_flask.InstanceMiddleware().assert_plugins_declared(app)


def test_core_instance_route_does_not_need_plugin():
    app = Flask(__name__)

    @app.route(
        "/server/<address>/<port>/about", endpoint="instance_routes.instance_about"
    )
    def instance_about(address, port):
        return "ok"

    web_flask.InstanceMiddleware().assert_plugins_declared(app)


@pytest.mark.parametrize("plugin_active", [False, True])
def test_proxy_route_checks_plugin_is_active(monkeypatch, plugin_active):
    app = Flask(__name__)
    proxy = web_flask.InstanceProxyBlueprint(
        "instance_proxy", __name__, url_prefix="/proxy/<address>/<port>"
    )

    @proxy.route("/fakeplugin/db", methods=["POST"])
    @web_flask.plugin_name("fakeplugin")
    def fakeplugin_proxy(**_):
        return "ok"

    app.register_blueprint(proxy)
    middleware = web_flask.InstanceMiddleware()
    middleware.app = app

    plugins = [FakePlugin("fakeplugin")] if plugin_active else []
    instance = FakeInstance(plugins=plugins)
    monkeypatch.setattr(web_flask, "get_instance", lambda *_: instance)

    with app.test_request_context("/proxy/127.0.0.1/5432/fakeplugin/db", method="POST"):
        g.db_session = FakeDatabaseSession()
        g.apikey = False
        g.current_user = FakeUser()

        if plugin_active:
            middleware.load_instance_before_request()
            assert instance.status is None
        else:
            with pytest.raises(HTTPException) as exc:
                middleware.load_instance_before_request()

            assert exc.value.code == 403


@pytest.fixture
def client(monkeypatch):
    app = web_flask.create_app(SimpleNamespace(debug=False))
    app.testing = False
    app.config["VITEJS"] = "http://localhost:5173"
    # Skip session and authentication.
    app.before_request_funcs[None] = []
    app.teardown_request_funcs[None] = []

    @app.before_request
    def setup_request():
        g.db_session = FakeDatabaseSession()
        g.apikey = None
        g.current_user = None

    blueprint = web_flask.Blueprint(
        "instance_routes", __name__, url_prefix="/server/<address>/<port>"
    )

    @blueprint.route("/dashboard")
    @web_flask.plugin_name("dashboard")
    def dashboard():
        return "ok"

    monkeypatch.setattr(web_flask, "instance_routes", blueprint)
    monkeypatch.setattr(web_flask, "get_instance", lambda *_: None)
    web_flask.InstanceMiddleware(app)
    return app.test_client()


def test_unknown_instance_returns_404(client):
    response = client.get("/server/x/9999/dashboard")

    assert response.status_code == 404
    assert "Page not Found" in response.get_data(as_text=True)


def test_html_error_page_keeps_status_code(client):
    response = client.get("/nosuch")

    assert response.status_code == 404
    assert "Page not Found" in response.get_data(as_text=True)
