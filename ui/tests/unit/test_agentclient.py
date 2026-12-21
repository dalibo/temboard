import socket
from time import monotonic

import pytest
from temboardtoolkit.utils import DotDict


def test_agent_timeout(mocker):
    from temboardui.agentclient import TemboardAgentClient

    mocker.patch("temboardui.agentclient.sign_v1", return_value="")
    config = DotDict(
        signing_key=None, temboard=dict(ssl_ca_cert_file=None, agent_timeout=0.1)
    )
    # This server accepts connections and never answers.
    with socket.create_server(("127.0.0.1", 0)) as server:
        client = TemboardAgentClient.factory(config, *server.getsockname())
        start = monotonic()
        with pytest.raises(socket.timeout):
            client.get("/discover")
    assert monotonic() - start < 10
