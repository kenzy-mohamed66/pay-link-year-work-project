"""PLACEHOLDER, NOT SECURE: trusts headers until Member 1 provides real login."""
from fastapi import Header, HTTPException


def current_user(x_user_id: str = Header()) -> str:
    return x_user_id


def admin(x_user_id: str = Header(), x_role: str = Header()) -> str:
    if x_role != "ADMIN":
        raise HTTPException(403, "admin only")
    return x_user_id
