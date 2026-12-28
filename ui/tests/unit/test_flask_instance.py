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


class FakeAgent:
    def request(self, path, **_):
        self.path = path
        return self

    def json(self):
        return {}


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


@pytest.mark.parametrize(
    "category",
    [
        "Autovacuum",
        "Connections+and+Authentication+%2F+SSL",
        "%D0%90%D0%B2%D1%82%D0%BE%D0%BE%D1%87%D0%B8%D1%81%D1%82%D0%BA%D0%B0",
        "Connexions+et+authentification+%2F+S%C3%A9curit%C3%A9",
    ],
)
def test_generic_proxy_quotes_path(category):
    app = Flask(__name__)
    proxy = web_flask.InstanceProxyBlueprint(
        "instance_proxy", __name__, url_prefix="/proxy/<address>/<port>"
    )
    proxy.generic_proxy(
        "/pgconf/configuration/category/<path:category>", plugin="pgconf"
    )
    app.register_blueprint(proxy)
    app.instance = FakeAgent()

    path = f"/pgconf/configuration/category/{category}"
    response = app.test_client().get(f"/proxy/127.0.0.1/2345{path}")

    assert response.status_code == 200
    # Flask decodes %2F, agent accepts a bare slash in category.
    assert app.instance.path == path.replace("%2F", "/")
