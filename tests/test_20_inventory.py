import json

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select
from sh import ErrorReturnCode, temboard


def test_query_agent(ui_auto_configure, agent):
    client = temboard.bake("query-agent", _tty_in=True)

    # Error
    url = f"{agent.base_url}/bad-path"
    with pytest.raises(ErrorReturnCode):
        client(url)

    # GET
    url = f"{agent.base_url}/discover"
    out = client(url)
    data = json.loads(str(out))
    assert "postgres" in data


def test_about_temboard(admin_session, browser, ui_url):
    browser.get(ui_url + "/about")
    metadata = browser.select("#metadata").text
    assert "Version" in metadata
    browser.select("#buttonCopy").click()


def test_web_register(registered_agent, agent_conf, browser, pg_version, ui_url):
    browser.get(ui_url + "/settings/instances")
    port = agent_conf.get("temboard", "port")

    server, postgres, agent = range(1, 4)
    fmt = "table#tableInstances tr td:nth-child({col})".format

    assert "default" in browser.select(fmt(col=server)).text
    assert port in browser.select(fmt(col=agent)).text
    assert pg_version in browser.select(fmt(col=postgres)).text


@pytest.fixture(scope="module")
def cli_registered_agent2(agent2, agent2_conf):
    temboard(
        "register-instance",
        "0.0.0.0",
        agent2_conf.get("temboard", "port"),
        "--environment",
        "default",
    )
    return agent2


@pytest.fixture(scope="module")
def browse_settings_instance(browse_instance, browser_session):
    """Go to Settings tab of current instance."""
    browser_session.select("#linkSettings").click()


def test_delete_instance(
    cli_registered_agent2, browser, browse_settings_instance, agent2_conf
):
    port = agent2_conf.get("temboard", "port")
    browser.mincount("#tableInstances tr", 2)
    cli_instance_tr = [
        tr
        for tr in browser.select_all("#tableInstances tr")
        if f"0.0.0.0:{port}" in tr.text
    ][0]
    cli_instance_tr.find_element(
        by=By.CSS_SELECTOR, value="td button.buttonDelete"
    ).click()
    browser.clickable("#modalDeleteInstance button#buttonDelete").click()
    # Check the instance has been deleted
    assert all(
        f"0.0.0.0:{port}" not in tr.text
        for tr in browser.select_all("#tableInstances tbody tr")
    )


def test_about_instance(registered_agent, agent_conf, browser, ui_url):
    port = agent_conf.get("temboard", "port")
    browser.get(ui_url + "/server/0.0.0.0/" + port + "/about")
    browser.select(".postgres .version")
    browser.select(".temboard .plugins .pgconf")


def test_edit_instance(registered_agent, browser, ui_url):
    browser.get(ui_url + "/settings/instances")
    browser.select("td button.buttonEdit").click()
    browser.select("#inputNotifyUpdate").click()
    comment = browser.select("#inputCommentUpdate").get_attribute("value")
    assert "Registered by tests." == comment
    Select(browser.select("#selectEnvironmentUpdate")).select_by_visible_text("default")
    browser.select("#buttonSubmitUpdate").click()


def test_download_inventory(registered_agent, browser):
    browser.select("#linkSettings").click()
    download = browser.select("#buttonDownload")

    download.click()
    browser.select("#buttonDownload")  # Ensure page is still present.

    *_, filename = browser.list_download_filenames()
    assert filename.endswith(".csv")

    csv = browser.fetch_remote_file(filename).decode("utf-8")
    header, instance = csv.splitlines()

    assert "Hostname;Port" in header
    assert "default" in instance


def test_prometheus_targets(registered_agent, apikey, ui):
    res = ui.get(
        "/json/prometheus/targets", headers={"Authorization": f"Bearer {apikey}"}
    )
    res.raise_for_status()
    targets = res.json()
    assert len(targets) == 1
    target = targets[0]
    assert "labels" in target
    labels = target["labels"]
    assert "environment" in labels
    assert "instance" in labels
    assert "nodename" in labels
    assert "server" in labels
    assert "temboard_agent" in labels
    assert "targets" in target
    assert len(target["targets"]) == 1
