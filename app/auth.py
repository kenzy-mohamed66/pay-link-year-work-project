"""Who is calling: a signed token from /auth/login. The role is read from the
stored account, never from the request."""
from fastapi import Depends, Header, HTTPException

from app.security import read_token
from app.wiring import accounts


def current_user(authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    user_id = read_token(token, "login") if scheme == "Bearer" else None
    if user_id is None:
        raise HTTPException(401, "please log in")
    return user_id


def _require(*roles):
    def check(user_id: str = Depends(current_user)) -> str:
        if accounts.get(user_id).role not in roles:
            raise HTTPException(403, "not allowed for this account")
        return user_id

    return check


admin = _require("ADMIN")
support = _require("SUPPORT")
staff = _require("ADMIN", "SUPPORT")
agent = _require("AGENT")
