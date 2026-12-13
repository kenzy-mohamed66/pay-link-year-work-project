"""Log in the way a real client does."""
from itertools import count
from uuid import uuid4

from app.wiring import accounts

PASSWORD = "secret-pass-1"
_numbers = count(1)


def login(client, phone, password=PASSWORD):
    body = {"phone": phone, "password": password}
    token = client.post("/auth/login", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def staff_headers(client, role):
    """Create a staff account directly, as the start-up setup does."""
    phone = f"012{next(_numbers):08d}"
    user = accounts.register(f"{role} {uuid4().hex[:4]}", phone, role=role)
    accounts.set_password(user.id, PASSWORD)
    return login(client, phone)
