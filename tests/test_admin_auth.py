import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.admin_auth import (
    ACCESS_TOKEN_TTL_SECONDS,
    authenticate_operator,
    issue_access_token,
    verify_access_token,
)


SESSION_SECRET = "test-session-secret-that-is-at-least-32-bytes"


class AdminAuthTests(unittest.TestCase):
    def test_password_authentication_returns_normalized_role(self):
        with patch.dict(
            os.environ,
            {"ADMIN_PASSWORD": "test-admin-password", "AUTHORIZED_PASSWORD": "test-operator-password"},
        ):
            self.assertEqual(authenticate_operator(" ADMIN ", "test-admin-password"), "admin")
            self.assertEqual(
                authenticate_operator("authorized_person", "test-operator-password"),
                "authorized_person",
            )

    def test_password_authentication_rejects_wrong_password(self):
        with patch.dict(os.environ, {"ADMIN_PASSWORD": "test-admin-password"}):
            with self.assertRaises(HTTPException) as raised:
                authenticate_operator("admin", "wrong")
        self.assertEqual(raised.exception.status_code, 401)

    def test_signed_token_expires_and_cannot_be_tampered_with(self):
        token = issue_access_token("admin", SESSION_SECRET, now=1000)
        self.assertEqual(verify_access_token(token, SESSION_SECRET, now=1001), "admin")

        with self.assertRaises(HTTPException) as expired:
            verify_access_token(token, SESSION_SECRET, now=1000 + ACCESS_TOKEN_TTL_SECONDS)
        self.assertEqual(expired.exception.status_code, 401)

        payload, signature = token.split(".", 1)
        changed_signature = ("A" if signature[0] != "A" else "B") + signature[1:]
        with self.assertRaises(HTTPException) as tampered:
            verify_access_token(f"{payload}.{changed_signature}", SESSION_SECRET, now=1001)
        self.assertEqual(tampered.exception.status_code, 401)

    def test_short_session_secret_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            issue_access_token("admin", "short")
        self.assertEqual(raised.exception.status_code, 503)
