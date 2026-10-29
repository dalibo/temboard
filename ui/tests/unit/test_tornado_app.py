from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture(scope="session")
def executor():
    yield ThreadPoolExecutor(2)


def test_app_configure(mocker):
    from temboardui.web.tornado import WebApplication

    app = WebApplication()
    app.configure(debug=True)
    assert app.settings["autoreload"] is True


def test_app_route(mocker):
    from temboardui.web.tornado import WebApplication

    app = WebApplication()

    @app.route("/", methods=["GET", "POST"])
    def index(request):
        yield ""

    request = mocker.Mock(name="request", host_name="0.0.0.0", path="/")
    router = app.default_router
    handler = router.find_handler(request)
    kwargs = handler.handler_kwargs

    assert kwargs["methods"] == ["GET", "POST"]


def test_template(mocker):
    loader = mocker.patch("temboardui.web.tornado.render_template.loader")

    from temboardui.web.tornado import render_template

    response = render_template("test.html", var="toto")
    assert loader.load.called is True
    assert 200 == response.status_code


def test_make_error(mocker):
    rt = mocker.patch("temboardui.web.tornado.render_template")
    from temboardui.web.tornado import make_error
    from tornado.httputil import HTTPServerRequest

    response_kw = dict(
        name="request",
        current_user=None,
        handler=mocker.Mock(name="handler"),
        spec=HTTPServerRequest,
    )

    # Errors are rendered with HTML template
    response = make_error(
        mocker.Mock(path="/home", **response_kw), code=401, message=None
    )
    assert rt.called is True
    assert 401 == response.status_code

    # /json request has json errors
    response = make_error(
        mocker.Mock(json={"request": True}, **response_kw), code=401, message="Pouet"
    )

    assert "Pouet" == response.body["error"]
    assert 401 == response.status_code

    # ?noerror=1 request always has empty 200 response
    request = mocker.Mock(path="/json/settings/roles", **response_kw)
    request.handler.get_argument.return_value = "1"
    response = make_error(request, code=401, message="Pouet")

    assert not response.body
    assert 200 == response.status_code
