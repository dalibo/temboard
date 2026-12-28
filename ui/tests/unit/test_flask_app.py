from types import SimpleNamespace

import pytest
from flask import Flask


def test_csv():
    from temboardui.web.flask import csvify

    response = csvify("1,2")
    assert "1,2" == response.get_data(as_text=True)
    assert "text/csv" == response.headers["Content-Type"]

    response = csvify([(1, 2)])
    assert "1,2" in response.get_data(as_text=True).splitlines()
    assert "text/csv" == response.headers["Content-Type"]

    with pytest.raises(ValueError):
        csvify({"a": "b"})


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer ", "s3cret"])
def test_malformed_authorization_header(header):
    from temboardui.web.flask import APIKeyMiddleware, error_handler

    app = Flask(__name__)
    app.temboard = SimpleNamespace(
        config=SimpleNamespace(auth=SimpleNamespace(allowed_ip=["127.0.0.0/8"])),
        debug=False,
    )
    app.register_error_handler(Exception, error_handler)
    APIKeyMiddleware(app)

    response = app.test_client().get(
        "/json/prometheus/targets", headers={"Authorization": header}
    )

    assert 400 == response.status_code
    assert {"error": "Malformed Authorization header"} == response.json
