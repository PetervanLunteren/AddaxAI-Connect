"""The request log names the user of a request that checked a login.

"Outgoing response" is written by the middleware after the route has run. A
context variable that the login check sets does not reach it there, so the
check puts the user's id on the request (auth/users.py, logged_in).
"""
import os
import sys
from types import SimpleNamespace

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

import auth.users as users
from middleware import logging as request_logging


def app_with(monkeypatch, user):
    """The real middleware and login wrapper, around a check that answers
    with this user, or with nobody."""
    async def check():
        return user

    monkeypatch.setattr(users.fastapi_users, "current_user", lambda **rules: check)
    app = FastAPI()
    app.add_middleware(request_logging.RequestLoggingMiddleware)

    @app.get("/")
    async def route(user=Depends(users.logged_in(active=True, optional=True))):
        return {}

    return app


def response_lines(monkeypatch, user) -> list:
    written = []
    monkeypatch.setattr(request_logging.logger, "info", lambda message, **fields: written.append((message, fields)))
    TestClient(app_with(monkeypatch, user)).get("/")
    return [fields for message, fields in written if message == "Outgoing response"]


def test_the_request_line_names_the_visitor_not_the_web_server(monkeypatch):
    # Nginx puts the visitor's address in X-Real-IP. The socket address is
    # the same for every request, so it says nothing about who knocked.
    written = []
    monkeypatch.setattr(request_logging.logger, "info", lambda message, **fields: written.append((message, fields)))
    TestClient(app_with(monkeypatch, None)).get("/", headers={"x-real-ip": "203.0.113.9"})
    [line] = [fields for message, fields in written if message == "Incoming request"]
    assert line["client"] == "203.0.113.9"


def test_the_response_line_names_the_user(monkeypatch):
    [line] = response_lines(monkeypatch, SimpleNamespace(id=42))
    assert line["user_id"] == 42


def test_a_request_without_a_login_has_no_user(monkeypatch):
    [line] = response_lines(monkeypatch, None)
    assert line["user_id"] is None
