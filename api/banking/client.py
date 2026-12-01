"""Thin client for the Enable Banking API.

Every request carries a short-lived JWT signed with the application's private
key. The key only ever lives on the server (a file, path from settings), never
in the repo and never in the browser."""

import time
from pathlib import Path

import jwt
import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

API_URL = "https://api.enablebanking.com"
TOKEN_TTL = 3600  # the API rejects anything above 24 hours


class BankingError(Exception):
    def __init__(self, status, body):
        super().__init__(f"Enable Banking answered {status}: {body}")
        self.status = status
        self.body = body


def make_token():
    app_id = settings.ENABLE_BANKING_APP_ID
    key_path = settings.ENABLE_BANKING_KEY_PATH
    if not app_id or not key_path:
        raise ImproperlyConfigured(
            "Set ENABLE_BANKING_APP_ID and ENABLE_BANKING_KEY_PATH to use banking."
        )
    now = int(time.time())
    return jwt.encode(
        {
            "iss": "enablebanking.com",
            "aud": "api.enablebanking.com",
            "iat": now,
            "exp": now + TOKEN_TTL,
        },
        Path(key_path).read_text(),
        algorithm="RS256",
        headers={"typ": "JWT", "kid": app_id},
    )


def _request(method, path, **kwargs):
    response = requests.request(
        method,
        API_URL + path,
        headers={"Authorization": f"Bearer {make_token()}"},
        timeout=30,
        **kwargs,
    )
    if response.status_code >= 400:
        raise BankingError(response.status_code, response.text)
    return response.json()


def list_banks(country):
    return _request("GET", "/aspsps", params={"country": country})["aspsps"]


def start_auth(bank_name, country, redirect_url, state, valid_until):
    """Returns {"url": ..., "authorization_id": ...}; send the user to `url`."""
    return _request(
        "POST",
        "/auth",
        json={
            "access": {"valid_until": valid_until},
            "aspsp": {"name": bank_name, "country": country},
            "state": state,
            "redirect_url": redirect_url,
            "psu_type": "personal",
        },
    )


def create_session(code):
    return _request("POST", "/sessions", json={"code": code})


def fetch_transactions(account_uid, date_from, date_to):
    """Yields raw transaction dicts, following the bank's paging."""
    params = {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
    while True:
        page = _request("GET", f"/accounts/{account_uid}/transactions", params=params)
        yield from page.get("transactions", [])
        key = page.get("continuation_key")
        if not key:
            return
        params["continuation_key"] = key
