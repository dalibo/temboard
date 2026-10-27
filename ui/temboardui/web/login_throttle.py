from datetime import datetime, timedelta, timezone
from logging import getLogger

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

    logger.debug("IP %s failures: %d", ip, ip_failure.count if ip_failure else 0)
    if ip_failure and ip_failure.count >= login_max_failure_ip:
        # IP has exceeded the maximum allowed login failures, return the remaining lockout time.
        return ip_failure.failed_at + login_attempts_interval - now

    try:
        account_failure = (
            LoginFailure.select(LoginFailureKind.ACCOUNT.value, username)
            .with_session(session)
            .one()
        )
    except NoResultFound:
        account_failure = None

    logger.debug(
        "Account %s failures: %d",
        username,
        account_failure.count if account_failure else 0,
    )
    if account_failure and account_failure.count >= login_max_failure_account:
        # Account has exceeded the maximum allowed login failures, return the remaining lockout time.
        return account_failure.failed_at + login_attempts_interval - now

    return None


def record_login_failure(session, ip, username):
    # Record a login failure for both the IP and the account.
    # Return the recorded login failures for both the IP and the account.
    logger.debug("Recording login failure for IP '%s' and account '%s'.", ip, username)
    ip_failure = (
        LoginFailure.upsert(LoginFailureKind.IP.value, ip).with_session(session).one()
    )
    account_failure = (
        LoginFailure.upsert(LoginFailureKind.ACCOUNT.value, username)
        .with_session(session)
        .one()
    )
    session.commit()
    return (ip_failure, account_failure)


def purge_login_failures(session, older_than):
    logger.debug("Purging login failures older than '%s'.", older_than)
    session.execute(LoginFailure.purge(older_than))
    session.commit()


def clear_login_failures(session, ip, username):
    logger.debug("Clearing login failures for IP '%s' and account '%s'.", ip, username)
    session.execute(LoginFailure.delete(ip, username))
    session.commit()
