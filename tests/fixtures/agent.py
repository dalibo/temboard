import logging
import os.path
import subprocess
import sys
from configparser import ConfigParser
from getpass import getuser
from pathlib import Path
from textwrap import dedent

import httpx
import pytest
from sh import (
    ErrorReturnCode,
    TimeoutException,
    # Use bare sudo instead of contrib to ensure non interactive sudo.
    sudo,
)
from sh import env as env_cmd

from .utils import copy_files, retry_http

logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def agent(agent_configured, agent_env, pguser, sudo_pguser, ui, workdir):
    """
    Run configured temBoard agent.

    The agent is a subprocess of pytest.
    """

    yield from run_agent(agent_env, sudo_pguser, workdir)


@pytest.fixture(scope="session")
def agent2(agent2_configured, agent2_env, pguser, sudo_pguser, ui, workdir):
    """
    Run secondary temBoard agent.

    Secondary agent actually monitors the same PostgreSQL instance.
    Use this agent only to test agent administration: registration, auth, etc.

    The agent is a subprocess of pytest.
    """

    yield from run_agent(agent2_env, sudo_pguser, workdir)


def run_agent(env, sudo_pguser, workdir):
    sudo_pguser("temboard-agent", "fetch-key", _env=env)

    proc = sudo_pguser(
        "temboard-agent",
        # This --config is redundant, its only to pad place in cmdline for
        # setproctitle.
        "--config",
        env["TEMBOARD_CONFIGFILE"],
        _bg=True,
        _env=env,
    )
    assert proc.is_alive()

    client = httpx.Client(
        base_url=f"https://0.0.0.0:{env['TEMBOARD_PORT']}", verify=False
    )
    client.proc = proc
    logger.info("Waiting for agent to come up.")
    for attempt in retry_http():
        with attempt:
            client.get("/")

    yield client  # used by query_agent fixture.

    logger.info("Stopping temBoard agent.")
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except TimeoutException:
        logger.info("Killing temBoard agent.")
        proc.kill()
        proc.wait(timeout=5)
    except ErrorReturnCode as e:
        logger.info("temBoard agent exited with code %s.", e.exit_code)

    if "CI" not in os.environ:
        return

    name = Path(env["TEMBOARD_CONFIGFILE"]).parent.parent.name
    candidates = [
        workdir / "var/log" / name / "auto-configure.log",
        workdir / f"var/log/{name}-auto-configure.log",
        workdir / "var/log" / name / "serve.log",
    ]
    copy_files(candidates, Path("tests/logs"))


@pytest.fixture(scope="session")
def agent_conf(agent_configured, agent_env) -> ConfigParser:
    """
    Read configure temBoard agent configuration as a ConfigParser object.
    """

    config = ConfigParser()
    config.read(agent_env["TEMBOARD_CONFIGFILE"])
    return config


@pytest.fixture(scope="session")
def agent2_conf(agent2_configured, agent2_env) -> ConfigParser:
    """
    Read secondary temBoard agent configuration as a ConfigParser object.
    """

    config = ConfigParser()
    config.read(agent2_env["TEMBOARD_CONFIGFILE"])
    return config


@pytest.fixture(scope="session")
def agent_configured(agent_env, agent_sharedir, postgres, pguser, ui_url, workdir):
    """
    Configure temBoard agent for the postgres instance.
    """

    yield from auto_configure_agent(agent_env, agent_sharedir, pguser, ui_url, workdir)


@pytest.fixture(scope="session")
def agent2_configured(agent2_env, agent_sharedir, postgres, pguser, ui_url, workdir):
    """
    Configure secondary temBoard agent for the postgres instance.
    """

    yield from auto_configure_agent(agent2_env, agent_sharedir, pguser, ui_url, workdir)


def auto_configure_agent(env, share, pguser, ui_url, workdir):
    auto_configure = share / "auto_configure.sh"
    etcdir = Path(env["TEMBOARD_CONFIGFILE"]).parent
    name = etcdir.parent.name
    logdir = workdir / "var/log" / name
    logdir.mkdir(parents=True, exist_ok=True)
    vardir = workdir / "var" / name

    if "CI" in os.environ:
        logfile = workdir / f"var/log/{name}-auto-configure.log"
    else:
        logfile = logdir / "auto-configure.log"

    env = dict(
        env,
        ETCDIR=str(etcdir.parent),
        LOGDIR=str(logdir),
        LOGFILE=str(logfile),
        SYSUSER=pguser,
        VARDIR=str(vardir),
    )

    logger.info("Calling %s.", auto_configure)
    try:
        subprocess.run([auto_configure, ui_url], env=env).check_returncode()
    except Exception:
        sys.stderr.write(logfile.read_text())
        raise

    extra_etc = etcdir / "temboard-agent.conf.d/tests-extra.conf"
    extra_etc.write_text(
        dedent(f"""\
    [temboard]
    external_url = https://0.0.0.0:{env["TEMBOARD_PORT"]}

    [logging]
    method = file
    destination = {logdir}/serve.log
    level = DEBUG
    """)
    )

    yield

    logger.info("Purging agent installation.")
    purge = share / "purge.sh"
    try:
        subprocess.run([purge, "temboard-tests"], env=env).check_returncode()
    except Exception:
        sys.stderr.write(logfile.read_text())
        raise


@pytest.fixture(scope="session")
def agent_env(env, fqdn, workdir):
    """
    Generate environment for temBoard agent processes.
    """

    return make_agent_env(
        env,
        workdir,
        "",  # no suffix
        fqdn,
        52345,
    )


@pytest.fixture(scope="session")
def agent2_env(env, fqdn, workdir):
    """
    Generate environment for secondary temBoard agent processes.
    """

    return make_agent_env(env, workdir, "2", fqdn, 52346)


def make_agent_env(env, workdir, suffix, fqdn, port):
    dirname = "temboard-agent" if "CI" in os.environ else "agent"
    dirname = f"{dirname}{suffix}"

    return dict(
        env,
        PGDATABASE="postgres",
        PGHOST=str(workdir / "run/postgresql"),
        PGPASSWORD="S3cret_postgres",
        PGPORT="55432",
        PGUSER="postgres",
        TEMBOARD_CONFIGFILE=str(
            workdir / "etc" / dirname / "temboard-tests/temboard-agent.conf"
        ),
        TEMBOARD_HOSTNAME=fqdn,
        TEMBOARD_LOGGING_LEVEL="DEBUG",
        TEMBOARD_PORT=str(port),
    )


@pytest.fixture(scope="session")
def agent_sharedir():
    """
    Search for agent share/ directory.
    """

    candidates = [
        # rpm/deb
        "/usr/share/temboard-agent",
        # development
        "agent/share/",
    ]

    for candidate in candidates:
        if os.path.isdir(candidate):
            logger.info("Using %s.", candidate)
            return Path(candidate)


@pytest.fixture(scope="session")
def sudo_pguser(pguser, agent_env):
    """Return amoffat/sh command to eventually run commands as another user."""
    if pguser == getuser():
        # Use /bin/env as a noop.
        cmd = env_cmd
    else:
        cmd = sudo.bake(
            non_interactive=True,
            set_home=True,
            preserve_env=True,
            user=pguser,
            _in=None,
        )
        cmd = cmd.bake("env")

    return cmd.bake(f"PATH={os.environ['PATH']}", _env=agent_env)
