import base64
import email.utils
import json
import logging
from email.mime.text import MIMEText
from smtplib import SMTP, SMTP_SSL
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from argon2.exceptions import InvalidHashError
from sqlalchemy.orm.exc import NoResultFound

from temboardui.crypto import argon2_hash_password, argon2_verify_password
from temboardui.errors import TemboardUIError
from temboardui.model.orm import Instance, Role

logger = logging.getLogger(__name__)

"""
Instances
"""


def get_instance(session, agent_address, agent_port):
    return Instance.get(agent_address, agent_port).with_session(session).first()


"""
Roles
"""


def get_role_by_auth(session, role_name, role_password):
    try:
        role: Role = (
            session.query(Role)
            .filter(Role.role_name == str(role_name), Role.is_active.is_(True))
            .one()
        )
        if role.needs_password_rehash(role_password):
            logger.info("Rehashing password for role '%s'", role_name)
            role.role_password = argon2_hash_password(role_password)
            session.commit()
        if not argon2_verify_password(role.role_password, role_password):
            raise TemboardUIError(400, f"Wrong user/password for user {role_name}")
        return role
    # needs_password_rehash may raise InvalidHashError on wrong password.
    # The stored password matches the old hash format but the given password is different.
    # Executing check_needs_rehash on old hash format will raise InvalidHashError.
    except (NoResultFound, InvalidHashError):
        raise TemboardUIError(400, f"Wrong user/password for user {role_name}")


def send_mail(
    host,
    port,
    subject,
    content,
    emails,
    tls=False,
    login=None,
    password=None,
    from_addr=None,
):
    msg = MIMEText(content, "plain", "utf-8")
    msg["Subject"] = subject
    # Add RFC 5322 headers for MUA and spam filters.
    from_addr = from_addr or "temboard@undefined"
    msg["From"] = from_addr
    msg["Date"] = email.utils.formatdate(localtime=True)
    if isinstance(emails, str):
        emails = [emails]
    if len(emails) == 1:
        msg["To"] = emails[0]
    else:
        msg["To"] = "undisclosed recipients"
        msg["Bcc"] = ", ".join(emails)
    msg["Message-ID"] = email.utils.make_msgid()

    try:
        if tls:
            smtp = SMTP_SSL(host, port)
        else:
            smtp = SMTP(host, port)

        if login and password:
            logger.debug("Authenticating to SMTP server as %s.", login)
            smtp.login(login, password)

        smtp.sendmail(from_addr, emails, msg.as_string())
        smtp.quit()
    except Exception as e:
        raise TemboardUIError(
            500, "Could not send mail; %s\nSMTP connection may be misconfigured." % e
        )


def send_sms(config, content, phones):
    sid = config.twilio_account_sid
    token = config.twilio_auth_token
    from_ = config.twilio_from
    uri = "https://api.twilio.com/2010-04-01/Accounts/%s/Messages.json" % sid
    s = base64.b64encode(f"{sid}:{token}")

    errors = []
    for recipient in phones:
        req = Request(url=uri)
        req.add_header("Authorization", "Basic %s" % s)
        data = {"From": from_, "Body": content, "To": recipient}
        req.add_data(urlencode(data))
        try:
            urlopen(req)
        except HTTPError as e:
            response = json.loads(e.read())
            logger.error("Could not send SMS; %s" % response.get("message"))
            errors.append(recipient)
        except Exception as e:
            logger.error("Could not send SMS; %s" % e)
            errors.append(recipient)

    if errors:
        raise TemboardUIError(
            500,
            "Could not send SMS to %s; \n See logs for more information"
            % ", ".join(errors),
        )
