import unittest
from datetime import datetime, timedelta
from auth import verify_password
from routers.hr import Recovery, RecoveryTarget, ResetPassword, recovery_code, reset_password, issue_session
from unittest.mock import patch
from urllib.parse import urlparse, parse_qs

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from routers.hr import (GoogleStart, GoogleCode, GoogleIdentity, Ticket, User,
                        google_start, google_login, current)


@patch.dict("os.environ", {"GOOGLE_CLIENT_ID": "test.apps.googleusercontent.com",
                           "GOOGLE_CLIENT_SECRET": "test-secret"})
class GoogleTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        for model in (User, GoogleIdentity, Ticket, Recovery):
            model.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.redirect = "http://localhost:3000/oauth/callback"
        self.code = GoogleCode(redirect=self.redirect, code="sample", verifier="a"*64, role="employee")
        self.profile = dict(sub="123", email="Sam@gmail.com", email_verified=True)
        provider = patch("routers.hr.requests")
        self.api = provider.start()
        self.addCleanup(provider.stop)
        self.api.post.return_value.json.return_value = {"access_token": "token"}
        self.api.get.return_value.json.return_value = self.profile

    def test_google_password_reset(self):
        user = User(username="sam@gmail.com", role="admin", password="old")
        self.db.add(user)
        self.db.commit()
        issue_session(self.db, user.id, user.role, None)
        self.code.recovery = True
        result = google_login(self.code, self.db)
        self.assertNotIn("token", result)
        data = ResetPassword(username=user.username, code=result["resetCode"], password="new password")
        reset_password(data, self.db)
        self.assertTrue(verify_password(data.password, user.password))
        self.assertEqual(self.db.query(Ticket).count(), 0)
        with self.assertRaises(HTTPException):
            reset_password(data, self.db)

    def test_hr_code(self):
        admin = User(username="boss", role="admin", password="x")
        employee = User(username="sam", role="employee", password="x")
        self.db.add_all([admin, employee])
        self.db.commit()
        target = RecoveryTarget(username="sam")
        with self.assertRaises(HTTPException):
            recovery_code(target, employee, self.db)
        with self.assertRaises(HTTPException):
            recovery_code(RecoveryTarget(username="boss"), admin, self.db)
        old = recovery_code(target, admin, self.db)["resetCode"]
        new = recovery_code(target, admin, self.db)["resetCode"]
        data = ResetPassword(username="sam", code=old, password="replacement")
        with self.assertRaises(HTTPException):
            reset_password(data, self.db)
        self.db.query(Recovery).one().expires = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        data.code = new
        with self.assertRaises(HTTPException):
            reset_password(data, self.db)
        data.code = recovery_code(target, admin, self.db)["resetCode"]
        reset_password(data, self.db)
        self.assertTrue(verify_password(data.password, employee.password))

    def test_start(self):
        flow = google_start(GoogleStart(redirect=self.redirect))
        params = parse_qs(urlparse(flow["url"]).query)
        self.assertEqual(params["state"], [flow["state"]])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertNotIn(flow["verifier"], flow["url"])
        self.assertNotIn("test-secret", flow["url"])
        with self.assertRaises(HTTPException):
            google_start(GoogleStart(redirect="https://example.com/oauth/callback"))

    def test_pending_then_approved(self):
        self.assertTrue(google_login(self.code, self.db)["pending"])
        self.assertEqual(self.db.query(Ticket).count(), 0)
        user = self.db.query(User).one()
        user.role = "employee"
        self.db.commit()
        response = google_login(self.code, self.db)
        self.assertEqual(current("Bearer " + response["token"], self.db).id, user.id)
        self.assertEqual(self.api.post.call_args.kwargs["data"]["code_verifier"], self.code.verifier)
        user.role = "disabled"
        self.db.commit()
        with self.assertRaises(HTTPException):
            google_login(self.code, self.db)

    def test_existing_admin(self):
        self.db.add(User(username="Sam@gmail.com", role="admin", password="x"))
        self.db.commit()
        with self.assertRaises(HTTPException):
            google_login(self.code, self.db)
        self.code.role = "admin"
        self.assertIn("token", google_login(self.code, self.db))
        self.assertEqual(self.db.query(User).count(), 1)

    def test_no_escalation(self):
        self.code.role = "admin"
        with self.assertRaises(HTTPException):
            google_login(self.code, self.db)
        self.code.role = "employee"
        self.profile["email_verified"] = False
        with self.assertRaises(HTTPException):
            google_login(self.code, self.db)
        self.assertEqual(self.db.query(User).count(), 0)
        self.assertEqual(self.db.query(Ticket).count(), 0)
