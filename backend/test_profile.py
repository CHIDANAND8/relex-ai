from unittest import TestCase
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from auth import hash_password, verify_password
from routers.profile import (Profile, Details, Verification, PasswordChange,
                             save_profile, profile, change_password, verify_mobile)
from routers.hr import User, Ticket, Recovery, issue_session, current, clear_memory, ask, Question, Entry
from services.workspace_memory import Turn, history
from models import AdminFeed


class ProfileTests(TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        for model in (User, Profile, Ticket, Recovery, Entry, Turn, AdminFeed):
            model.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.a = User(username="sam", password="x", role="employee")
        self.b = User(username="lee", password="x", role="employee")
        self.db.add_all([self.a, self.b])
        self.db.commit()

    @patch.dict("os.environ", {"TWILIO_ACCOUNT_SID":"test","TWILIO_AUTH_TOKEN":"test","TWILIO_VERIFY_SERVICE_SID":"test"})
    @patch("routers.profile.requests.post")
    def test_phone(self, post):
        for values in [dict(phone="123"),dict(dob="2099-01-01"),dict(email="bad")]:
            with self.assertRaises(HTTPException):
                save_profile(Details(confirmed=True, **values), self.a, self.db)
        data = Details(phone="+91 98765 43210", confirmed=True)
        self.assertFalse(save_profile(data, self.a, self.db)["verified"])
        self.assertFalse(profile(self.b, self.db)["details"])
        post.return_value.json.return_value = {"to":"+919876543210","sid":"test"}
        verify_mobile(Verification(), self.a, self.db)
        post.return_value.json.return_value = {"to":"+919876543210","status":"approved"}
        self.assertTrue(verify_mobile(Verification(code="123456"), self.a, self.db)["verified"])
        data.phone = "+919876543211"
        self.assertFalse(save_profile(data, self.a, self.db)["verified"])

    def test_password(self):
        self.a.password = hash_password("current test password")
        first, second = [issue_session(self.db, self.a.id, "employee", None)["token"] for i in range(2)]
        data = PasswordChange(current_password="incorrect",new_password="replacement password")
        with self.assertRaises(HTTPException):
            change_password(data, first, self.a, self.db)
        data.current_password = "current test password"
        change_password(data, first, self.a, self.db)
        self.assertTrue(verify_password(data.new_password,self.a.password))
        self.assertEqual(current(first,self.db), self.a)
        with self.assertRaises(HTTPException):
            current(second,self.db)

    @patch("services.workspace_answers.nvidia_chat")
    def test_memory(self, model):
        model.return_value = "A blue bicycle"
        ask(Question(text="Suggest a birthday gift",chat=True), self.a,self.db)
        self.db.expire_all()
        ask(Question(text="Make it cheaper",chat=True), self.a,self.db)
        self.assertEqual(model.call_args.args[0][-2]["content"], "A blue bicycle")
        self.assertEqual(len(history(self.db,self.a)["items"]),2)
        self.assertEqual(history(self.db,self.b)["items"],[])
        ask(Question(text="Explain photosynthesis",chat=True), self.a,self.db)
        self.assertEqual(len(model.call_args.args[0]),2)
        clear_memory(self.a,self.db)
        self.assertEqual(history(self.db,self.a)["items"],[])

    @patch.dict("os.environ", {"HR_AI_USE_RECORDS":"0"})
    @patch("services.workspace_answers.nvidia_chat")
    def test_private_memory(self, model):
        self.db.add(AdminFeed(title="Salary",target_user="sam",content="Net pay 25000"))
        self.db.commit()
        ask(Question(text="What is my salary?"), self.a,self.db)
        reply = ask(Question(text="Repeat that"), self.a,self.db)
        self.assertIn("25000",reply["reply"])
        model.assert_not_called()
