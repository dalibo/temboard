from flask import current_app as app
from itsdangerous import URLSafeTimedSerializer


def make_token_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(app.temboard.config.temboard.cookie_secret)
