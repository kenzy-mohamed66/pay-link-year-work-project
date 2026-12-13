"""PLACEHOLDER, NOT SECURE: trusts headers until Member 1 provides real login."""
from fastapi import Header, HTTPException


def current_user(x_user_id: str = Header()) -> str:
    return x_user_id


def admin(x_user_id: str = Header(), x_role: str = Header()) -> str:
    if x_role != "ADMIN":
        raise HTTPException(403, "admin only")
    return x_user_id


def support(x_user_id: str = Header(), x_role: str = Header()) -> str:
    if x_role != "SUPPORT":
        raise HTTPException(403, "support only")
    return x_user_id


def staff(x_user_id: str = Header(), x_role: str = Header()) -> str:
    if x_role not in ("ADMIN", "SUPPORT"):
        raise HTTPException(403, "staff only")
    return x_user_id


def agent(x_user_id: str = Header(), x_role: str = Header()) -> str:
    if x_role != "AGENT":
        raise HTTPException(403, "agents only")
    return x_user_id
