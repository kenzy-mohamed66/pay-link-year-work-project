"""Password hashing and signed tokens, using only the standard library."""
import base64
import hashlib
import hmac
import os
import secrets
import time

# Without AUTH_SECRET, tokens stop working when the app restarts.
SECRET = (os.getenv("AUTH_SECRET") or secrets.token_hex(32)).encode()


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def check_password(password, stored):
    if not stored:
        return False
    salt, digest = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


def _sign(data):
    return hmac.new(SECRET, data.encode(), hashlib.sha256).hexdigest()


def make_token(user_id, purpose, seconds):
    text = f"{purpose}|{user_id}|{int(time.time()) + seconds}"
    data = base64.urlsafe_b64encode(text.encode()).decode()
    return f"{data}.{_sign(data)}"


def read_token(token, purpose):
    """The user ID, or None if the token is forged, expired or for another use."""
    data, _, signature = token.partition(".")
    if not hmac.compare_digest(_sign(data).encode(), signature.encode()):
        return None
    used_for, user_id, expires = base64.urlsafe_b64decode(data).decode().split("|")
    if used_for != purpose or int(expires) < time.time():
        return None
    return user_id
