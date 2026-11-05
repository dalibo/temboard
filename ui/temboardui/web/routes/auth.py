from __future__ import annotations

import logging

import flask
from flask import current_app as app
from flask import (
    flash,
    g,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from itsdangerous import BadData, BadSignature, SignatureExpired
from temboardtoolkit import validators
from tornado.web import create_signed_value

from temboardui.application import (
    gen_cookie,
    get_role_by_auth,
    hash_password,
    send_mail,
)
from temboardui.errors import TemboardUIError
from temboardui.web import login_throttle

from ...crypto import make_token_serializer
from ...model import orm
from ..flask import admin_required, anonymous_allowed, transaction, validating

logger = logging.getLogger(__name__)


@app.route("/logout")
def logout():
    response = make_response(redirect("/"))
    response.delete_cookie("temboard")
    return response


@app.route("/login")
@anonymous_allowed
def login():
    if g.current_user:
        return redirect("/home")
    return render_template("login.html", headerbar=False)


@app.route(r"/json/login", methods=["POST"])
@anonymous_allowed
def json_login():
    username = request.json["username"]
    password = request.json["password"]

    if (
        retry_delay := login_throttle.check_login_allowed(
            g.db_session, request.remote_addr, username
        )
    ) is not None:
        minutes, seconds = divmod(retry_delay.total_seconds(), 60)
        response = make_response(
            jsonify(
                {
                    "error": f"Too many login attempts. Please wait {minutes:.0f} minutes and {seconds:.0f} seconds before trying again."
                }
            )
        )
        response.status_code = 429
        return response

    response = make_response(jsonify({"message": "OK"}))
    passhash = hash_password(username, password).decode("utf-8")

    try:
        role = get_role_by_auth(g.db_session, username, passhash)
    except TemboardUIError as e:
        logger.error("Login failed: %s", e)
        ip_failure, account_failure = login_throttle.record_login_failure(
            g.db_session, request.remote_addr, username
        )
        # Check if the account or IP has exceeded the maximum allowed login failures.
        # This way the user is informed immediately if they are locked out
        # due to too many failed login attempts.
        if (
            account_failure.count >= login_throttle.login_max_failure_account
            or ip_failure.count >= login_throttle.login_max_failure_ip
        ):
            minutes, seconds = divmod(
                login_throttle.login_attempts_interval.total_seconds(), 60
            )
            response = make_response(
                jsonify(
                    {
                        "error": f"Too many login attempts. Please wait {minutes:.0f} minutes and {seconds:.0f} seconds before trying again."
                    }
                )
            )
            response.status_code = 429
            return response
        response = make_response(jsonify({"error": "Wrong username/password."}))
        response.status_code = 401
        return response

    logger.info("Role '%s' authentificated.", role.role_name)
    # Clear any recorded login failures for this IP and account
    # after successful authentication.
    login_throttle.clear_login_failures(g.db_session, request.remote_addr, username)
    secret_cookie = create_signed_value(
        app.temboard.config.temboard.cookie_secret,
        "temboard",
        gen_cookie(role.role_name, passhash),
    )
    response.set_cookie(
        "temboard",
        secret_cookie.decode(),
        secure=True,
        max_age=app.temboard.config.temboard.cookie_timeout,
    )
    return response


@app.route("/reset-password", methods=["GET"])
@anonymous_allowed
def reset_password():
    return render_template("reset-password.html", headerbar=False)


@app.route("/json/reset-password", methods=["POST"])
@anonymous_allowed
def json_reset_pwd():
    if request.method == "POST":
        data = request.json
        identifier = data.get("identifier")

        role = (
            g.db_session.query(orm.Role)
            .filter(
                (orm.Role.role_name == identifier) | (orm.Role.role_email == identifier)
            )
            .first()
        )

        if role:
            external_url = app.temboard.config.temboard.external_url
            if not external_url:
                logger.error(
                    "Cannot send password reset email: "
                    "temboard.external_url is not configured."
                )
                return jsonify(
                    {
                        "error": "Password reset is not configured. Please contact administrator."
                    }
                ), 500

            serializer = make_token_serializer()
            token = serializer.dumps(
                role.role_name,
                # Seed token with current (lost) password hash.
                # This way, the token is invalidated by password reset.
                salt="pwd-reset:" + (role.role_password or ""),
            )
            link = url_for("reset_token", token=token, _external=True)
            content = f"""
            Hello {role.role_name},

            A password reset for your temBoard account has been requested.

            Click the link below to reset your password (valid for 30 minutes):
            {link}

            If you did not request this, you can safely ignore this email.
            """

            try:
                send_mail(
                    host=app.temboard.config.notifications.smtp_host,
                    port=app.temboard.config.notifications.smtp_port,
                    subject="temBoard password reset",
                    content=content,
                    emails=[role.role_email],
                    tls=getattr(app.temboard.config.notifications, "smtp_tls", False),
                    login=getattr(
                        app.temboard.config.notifications, "smtp_login", None
                    ),
                    password=getattr(
                        app.temboard.config.notifications, "smtp_password", None
                    ),
                    from_addr=app.temboard.config.notifications.smtp_from_addr,
                )

            except TemboardUIError as e:
                logger.error("Failed to send email: %s", e)

            flash("A password reset link has been sent to your email.", "success")
            return jsonify()
        else:
            return jsonify({"error": "Invalid role or email."}), 400


def get_role_from_reset_token(token):
    serializer = make_token_serializer()

    # Unsafe load to get role_name.
    _, role_name = serializer.loads_unsafe(token)

    role = (
        g.db_session.query(orm.Role)
        .filter_by(role_name=role_name)
        .with_for_update()
        .first()
    )
    if not role:
        # Don't expose bad or correct role name.
        logger.warning("reset: Role not found: %s.", role_name)
        raise ValueError("This reset link is not valid.")

    try:
        # Strict check with one-time salt to invalidate token after password reset.
        serializer.loads(
            token, salt="pwd-reset:" + (role.role_password or ""), max_age=1800
        )
    except SignatureExpired:
        raise ValueError("Your reset link has expired. Please request a new one.")
    except BadSignature:
        logger.warning("reset: Password already changed?")
        raise ValueError("This reset link is not valid.")
    except BadData:
        raise ValueError("This reset link is not valid.")

    return role


@app.route("/reset-password/<token>", methods=["GET"])
@anonymous_allowed
def reset_token(token):
    try:
        # failfast bad token, before POST validation.
        get_role_from_reset_token(token)
    except ValueError as e:
        flash(str(e) or "Invalid token.", "error")
        return redirect(url_for("reset_password"))

    return render_template("reset-password-form.html", token=token, headerbar=False)


@app.route("/json/reset-password/<token>", methods=["POST"])
@anonymous_allowed
def json_reset_password(token):
    try:
        role = get_role_from_reset_token(token)
    except ValueError as e:
        # Possible improvement : use redirect with fetch on the client side (JS)
        flash(str(e) or "Invalid token.", "error")
        return jsonify({"redirectUrl": url_for("reset_password")}), 400

    data = request.json
    password = data.get("password")
    confirm = data.get("confirm")

    try:
        with validating():
            validators.password(password)
            if password != confirm:
                raise ValueError("Passwords do not match.")

            role.role_password = hash_password(role.role_name, password).decode("utf-8")
            g.db_session.commit()

    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    flash("Your password has been successfully reset.", "success")
    return jsonify()


@app.route("/json/users")
@admin_required
def get_users():
    return jsonify([u.asdict() for u in orm.Role.all().with_session(g.db_session)])


@app.route("/json/users", methods=["POST"])
@admin_required
@transaction
def post_user():
    if "password" not in request.json:
        raise flask.abort(400, "Password required.")
    role = orm.Role(groups=[])
    g.db_session.add(role)
    return put_user(user=role)


@app.route("/json/users/<name>")
@admin_required
def get_user(name):
    user = orm.Role.get(name).with_session(g.db_session).one_or_none()
    if user is None:
        flask.abort(404, "No such user.")
    return flask.jsonify(user.asdict())


@app.route("/json/users/<name>", methods=["PUT"])
@admin_required
@transaction
def put_user(name=None, user=None):
    if user is None:
        user = orm.Role.get(name).with_session(g.db_session).one_or_none()
    if user is None:
        flask.abort(404, "No such user.")

    j = request.json
    user.is_admin = j["is_admin"]
    user.is_active = j["is_active"]
    if j["name"] in {"temboard"}:
        raise flask.abort(400, "Reserved user name.")

    with validating():
        user.role_name = validators.slug(j["name"])
        if j["email"]:
            user.role_email = validators.email(j["email"])
        elif user.role_email:
            user.role_email = None  # Remove email
        if j["phone"]:
            user.role_phone = validators.phone(j["phone"])
        if j.get("password"):
            validators.password(j["password"])
            if j["password"] != j.get("password2"):
                raise ValueError("password mismatch")
            user.role_password = hash_password(user.role_name, j["password"]).decode(
                "utf-8"
            )
    g.db_session.flush()

    return flask.jsonify(user.asdict())


@app.route("/json/users/<name>", methods=["DELETE"])
@admin_required
@transaction
def delete_user(name):
    result = g.db_session.execute(orm.Role.delete(name))
    if result.rowcount == 0:
        flask.abort(404, "No such user.")
    return flask.jsonify()


@app.route("/json/groups/<path:groupname>/members/<username>")
@admin_required
def get_group_membership(groupname, username):
    row = g.db_session.execute(orm.Group.select_membership(groupname, username)).first()
    if not row:
        flask.abort(404, "No such membership.")

    return flask.jsonify({k: getattr(row, k) for k in row.keys()})


@app.route("/json/groups/<path:groupname>/members", methods=["POST"])
@admin_required
@transaction
def post_group_membership(groupname):
    gr = orm.Group.get(groupname).with_session(g.db_session).one_or_none()
    if not gr:
        flask.abort(404, "No such group.")

    g.db_session.execute(gr.insert_member(request.json["username"]))
    return flask.jsonify(
        username=request.json["username"], groupname=gr.name, profile=gr.description
    )


@app.route("/json/groups/<path:groupname>/members/<username>", methods=["DELETE"])
@admin_required
@transaction
def delete_group_membership(groupname, username):
    """Remove a user from a group."""
    result = g.db_session.execute(orm.Group.delete_member(groupname, username))
    if not result.rowcount:
        flask.abort(404, "No such membership.")

    return flask.jsonify()
