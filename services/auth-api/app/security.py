"""Password hashing and tokens. Pure functions, easy to test."""
import re
import time

import bcrypt
import jwt

ISSUER = "bozor-auth"
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,24}$")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def make_token(user_id: int, email: str, role: str, secret: str, ttl_minutes: int) -> str:
    now = int(time.time())
    claims = {"sub": str(user_id), "email": email, "role": role,
              "iss": ISSUER, "iat": now, "exp": now + ttl_minutes * 60}
    return jwt.encode(claims, secret, algorithm="HS256")


def read_token(token: str, secret: str) -> dict:
    """Raises jwt.InvalidTokenError if the token is bad, expired or not ours."""
    return jwt.decode(token, secret, algorithms=["HS256"], issuer=ISSUER,
                      options={"require": ["exp", "iss", "sub"]})


def validate_credentials(email: str, password: str) -> str | None:
    """Returns an error message, or None if the input is acceptable."""
    if not EMAIL_RE.match(email or ""):
        return "a valid email is required"
    if len(password or "") < 8:
        return "password must be at least 8 characters"
    if len(password) > 72:
        return "password must be at most 72 characters"
    return None
