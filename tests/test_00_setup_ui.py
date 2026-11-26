import csv

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sh import Command, temboard


@pytest.fixture(scope="session")
def python3():
    with open(temboard._path) as fo:
        shebang = fo.readline().strip()
    python = shebang[2:]
    assert python.startswith("/")
    assert "python" in python
    return Command(python)


@pytest.fixture(scope="session")
def vendor(python3):
    out = python3(
        c="import temboardui; print(temboardui.__path__[0]+'/_vendor', end='')"
    )
    return out.stdout.decode()


def test_start_ui(agent, ui, browser):
    # Start UI ASAP to save some times.
    pass


def test_setproctitle_script(python3, vendor):
    python3("toolkit/temboardtoolkit/proctitle.py", _env={"PYTHONPATH": vendor})


def test_setproctitle_inline(python3, vendor):
    python3(
        c="import temboardtoolkit.proctitle as pc; pc.test_main()",
        _env={"PYTHONPATH": vendor},
    )


def test_setproctitle_module(python3, vendor):
    python3(m="temboardtoolkit.proctitle", _env={"PYTHONPATH": vendor})


def test_temboard_version():
    out = temboard("--version")

    assert "temBoard " in out
    assert "Python " in out
    assert "Tornado " in out
    assert "psycopg2 " in out
    assert "libpq " in out
    assert "SQLAlchemy " in out


def test_temboard_help():
    temboard("--help")


def test_routes(ui_auto_configure, ui_sudo):
    assert "/login" in ui_sudo.temboard.routes()

    assert "/statements" in ui_sudo.temboard.routes("--sort")


def test_migratedb(ui_auto_configure):
    temboard("migratedb", "check")


def test_tasks_run(ui_auto_configure):
    out = temboard.tasks.run("?")

    assert "\ncollector\n" in out


def test_signing_key(ui):
    response = ui.get("/signing.key")
    response.raise_for_status()


def test_apikey_lifecycle(ui_auto_configure, ui_sudo):
    out = ui_sudo.temboard.apikey.create()
    reader = csv.reader(out)

    header = next(reader)
    assert "Id" in header
    assert "Secret" in header
    assert "Comment" in header
    assert "Expiration" in header

    key = next(reader)

    out = ui_sudo.temboard.apikey.list()
    reader = csv.reader(out)
    for row in reader:
        if row[0] == key[0]:
            break
    else:
        assert False, "Key not listed"

    ui_sudo.temboard.apikey.delete(key[0])
    out = ui_sudo.temboard.apikey.list()
    secret = key[1]
    assert secret not in out

    ui_sudo.temboard.apikey.purge()


def test_proctitle(ui):
    if b"sudo" in ui.proc.cmd[0]:  # CI case
        ppid = ui.proc.pid
        with open(f"/proc/{ppid}/task/{ppid}/children") as fo:
            children = fo.read()
        pid = int(children)
    else:  # dev case
        pid = ui.proc.pid

    with open(f"/proc/{pid}/cmdline") as fo:
        cmdline = fo.read()

    assert cmdline.startswith("temboard: web")

    with open(f"/proc/{pid}/task/{pid}/children") as fo:
        children = fo.read()
    children = children.split()

    for childpid in children:
        with open(f"/proc/{childpid}/cmdline") as fo:
            cmdline = fo.read().rstrip("\0")

        if not cmdline:  # Zombie
            continue

        assert cmdline.startswith("temboard: "), cmdline
        assert ": worker" in cmdline or ": scheduler" in cmdline


def test_autossl(ui):
    http_url = ui.base_url.copy_with(scheme="http")
    response = ui.get(http_url)

    assert 301 == response.status_code
    assert response.headers["location"].startswith("https://")


def test_login_logout(browser, ui_url):
    browser.get(ui_url + "/")

    browser.select("#inputUsername").send_keys("admin")
    browser.select("#inputPassword").send_keys("admin")
    browser.select(".card-body button").click()

    # Assert link to instances exists.
    browser.select("a[href='/settings/instances']")

    wait = WebDriverWait(browser, 10)
    wait.until(
        lambda driver: driver.execute_script("return document.readyState") == "complete"
    )
    dropdown_menu = wait.until(
        expected_conditions.visibility_of_element_located(
            (By.CSS_SELECTOR, "li.nav-item.dropdown a.dropdown-toggle")
        )
    )
    dropdown_menu.click()
    browser.select("a[href='/logout']").click()


def test_login_forgot_password_page(browser, ui_url):
    browser.get(ui_url + "/")
    browser.select('a[href="/reset-password"]').click()
    elem_inputIdentifier = browser.select("#inputIdentifier")
    assert elem_inputIdentifier.get_attribute("placeholder") == "Username or Email"
