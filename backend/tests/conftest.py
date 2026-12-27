"""Shared fixtures for iteration-5: session-token helpers."""
import os
import uuid
import requests
import pytest
from urllib.parse import urlsplit

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL or urlsplit(BASE_URL).hostname not in ("127.0.0.1", "localhost", "::1"):
    raise pytest.UsageError("Legacy integration tests require an explicit loopback REACT_APP_BACKEND_URL and a dedicated test database.")
API = f"{BASE_URL}/api"

DEFAULT_PW = "pw12345"


def register(session, nick, password=DEFAULT_PW):
    r = session.post(f"{API}/players/register", json={"nickname": nick, "password": password}, timeout=15)
    assert r.status_code == 200, f"register {nick} failed: {r.status_code} {r.text}"
    body = r.json()
    return body["player"], body["token"]


def login(session, nick, password=DEFAULT_PW):
    r = session.post(f"{API}/players/login", json={"nickname": nick, "password": password}, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["player"], r.json()["token"]


def unique_nick(prefix="TEST"):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="session")
def http():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.fixture(scope="session")
def admin_token(http):
    nick = os.environ.get("SAPPERS_TEST_ADMIN_NICK")
    password = os.environ.get("SAPPERS_TEST_ADMIN_PASSWORD")
    if not nick or not password:
        pytest.skip("Set credentials for a dedicated local test administrator.")
    response = http.post(f"{API}/players/login", json={"nickname": nick, "password": password}, timeout=15)
    if response.status_code != 200:
        pytest.skip("Unable to obtain a session for the dedicated local test administrator.")
    return response.json()["token"]
