import base64
from binascii import hexlify
from hashlib import sha512

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import current_app as app
from itsdangerous import URLSafeTimedSerializer

ph = PasswordHasher()


def make_token_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(app.temboard.config.temboard.cookie_secret)


def argon2_hash_password(password):
    return ph.hash(password)


def argon2_verify_password(hash_password, password):
    try:
        return ph.verify(hash_password, password)
    except VerifyMismatchError:
        return False


def hash_password(username, password):
    """
    Hash a password with the following formula:
        sha512(password + sha512(username))
    """
    bytes_password = hexlify(password.encode("utf-8"))
    bytes_sha_username = sha512(username.encode("utf-8")).digest()
    hpasswd = sha512(bytes_password + bytes_sha_username).digest()
    return base64.b64encode(hpasswd)
