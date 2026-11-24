from datetime import datetime, timedelta, timezone
from logging import getLogger

from flask import jsonify, make_response
from sqlalchemy.exc import NoResultFound

from temboardui.model.orm import LoginFailure, LoginFailureKind

logger = getLogger(__name__)

login_attempts_interval = timedelta(minutes=15)
login_max_failure_ip = 30
login_max_failure_account = 5


def check_login_allowed(session, ip, username):
    now = datetime.now(tz=timezone.utc)
    # remove all login failures older than the allowed interval
    purge_login_failures(session, now - login_attempts_interval)

    try:
        ip_failure = (
            LoginFailure.select(LoginFailureKind.IP.value, ip)
            .with_session(session)
            .one()
        )
    except NoResultFound:
        ip_failure = None

    if resp := check(ip_failure, login_max_failure_ip):
        logger.warning(
            "Throttling login for IP. address=%s failures=%d",
            ip,
            ip_failure.count if ip_failure else 0,
        )
        return resp

    try:
        account_failure = (
            LoginFailure.select(LoginFailureKind.ACCOUNT.value, username)
            .with_session(session)
            .one()
        )
    except NoResultFound:
        account_failure = None

    if resp := check(account_failure, login_max_failure_account):
        logger.warning(
            "Throttling login for user. name=%s failures=%d",
            username,
            account_failure.count if account_failure else 0,
        )
        return resp

    return None


def record_login_failure(session, ip, username):
    # Record a login failure for both the IP and the account.
    # Return the recorded login failures for both the IP and the account.
    ip = LoginFailure.upsert(LoginFailureKind.IP.value, ip).with_session(session).one()
    acc = (
        LoginFailure.upsert(LoginFailureKind.ACCOUNT.value, username)
        .with_session(session)
        .one()
    )
    session.commit()
    return check(ip, login_max_failure_ip) or check(acc, login_max_failure_account)


def purge_login_failures(session, older_than):
    session.execute(LoginFailure.purge(older_than))
    session.commit()


def clear_login_failures(session, ip, username):
    session.execute(LoginFailure.delete(ip, username))
    session.commit()


def check(failure, max_failures):
    """
    Check if the login failure count exceeds the maximum allowed failures.
    If not, return None; otherwise, return a 429 response with a retry delay.
    """

    if not failure or failure.count < max_failures:
        return None

    now = datetime.now(tz=timezone.utc)
    ttl = int((failure.failed_at + login_attempts_interval - now).total_seconds())
    minutes, seconds = divmod(ttl, 60)
    response = make_response(
        jsonify(
            {
                "error": f"Too many login attempts. Please wait {minutes:.0f} minutes and {seconds:.0f} seconds before trying again.",
                "ttl": ttl,
            }
        )
    )
    response.status_code = 429
    return response
