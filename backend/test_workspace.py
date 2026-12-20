import unittest
from io import BytesIO
from unittest.mock import patch
import shutil
import subprocess
import tempfile
from pathlib import Path

from fastapi import UploadFile, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from PIL import Image
from models import AdminFeed, User
from routers.hr import Entry, Attachment, Question, ask, upload, read_once
from services.workspace_files import convert, read_document
from services.prompt_files import sheet_text, intent
from services.workspace_answers import generate
from routers.hr import prompt
from services.workspace_memory import Turn


def file(name, content):
    return UploadFile(BytesIO(content), filename=name)


@patch.dict("os.environ", {"HR_AI_USE_RECORDS": "0"})
class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        for model in (User, AdminFeed, Entry, Attachment, Turn):
            model.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.sam = User(username="Sam", password="x", role="employee")
        self.hr = User(username="HR", password="x", role="admin")
        self.db.add_all([self.sam, self.hr,
                         AdminFeed(title="Salary", target_user="sam", content="Net pay 12345"),
                         AdminFeed(title="Salary", target_user="lee", content="Net pay 99999"),
                         AdminFeed(title="Benefits", target_user="ALL", content="Annual leave is 15 days")])
        self.db.commit()

    @patch.dict("os.environ", {"NVIDIA_API_KEY": "test"})
    @patch("services.ollama_service.get_groq_client")
    @patch("services.workspace_answers.requests.post")
    def test_provider_order(self, post, groq):
        post.return_value.json.return_value = {"choices": [{"message": {"content": "primary"}}]}
        self.assertEqual(generate("Hello"), "primary")
        groq.assert_not_called()
        post.return_value.json.return_value = {"choices": []}
        fallback = groq.return_value.with_options.return_value.chat.completions.create.return_value
        fallback.choices[0].message.content = "backup"
        self.assertEqual(generate("Hello"), "backup")
        post.reset_mock()
        ask(Question(text="What is my salary?"), self.sam, self.db)
        post.assert_not_called()

    def test_feed(self):
        for user, text in [(self.hr, "What is Sam's salary?"), (self.sam, "What is my salary?")]:
            reply = ask(Question(text=text), user, self.db)["reply"]
            self.assertIn("12345", reply)
            self.assertNotIn("99999", reply)
        self.assertIn("15 days", ask(Question(text="How many leave days?"), self.sam, self.db)["reply"])

    def test_prompt(self):
        def send(text, attachment=None):
            return prompt(text, attachment, False, "", self.sam, self.db)
        table = "Name,Days\nSam,12"
        for name in ("excel", "xl sheets", "xlsx"):
            result = send("text to " + name + ": " + table)
            self.assertIn("Sam,12", sheet_text(result.body))
        csv = send("convert this to CSV", file("table.xlsx", result.body))
        self.assertIn(b"Sam,12", csv.body)
        doc = send("text to doc: Monday meeting")
        self.assertIn("Monday meeting", read_document(doc.body, "docx"))
        reply = send("When is the meeting?", file("notes.docx", doc.body))
        self.assertIn("Monday", reply["reply"])
        self.assertEqual(self.db.query(Entry).count(), 0)
        self.assertEqual(intent("text to image: forest"), ("jpg", "forest"))
        self.assertEqual(intent("create a video of rain"), ("mp4", "rain"))
        self.assertEqual(intent("convert this image to video")[0], "mp4")
        self.assertIn("12345", send("my salary?")["reply"])

    def test_document(self):
        upload(file("letter.txt", b"Joining date 12 June"), "Sam", self.hr, self.db)
        for query, expected in [("When is my joining date?", "12 June"), ("What is my salary?", "couldn't find")]:
            self.assertIn(expected, ask(Question(text=query, document=1), self.sam, self.db)["reply"])
        other = User(username="Lee", role="employee", password="x")
        self.db.add(other)
        self.db.commit()
        self.assertNotIn("12 June", ask(Question(text="Joining date?", document=1), other, self.db)["reply"])

    def test_formats(self):
        for query, target in [("convert pdf into doc", "docx"), ("text to pdf", "pdf"),
                              ("image to video", "mp4"), ("video into image", "jpg"),
                              ("video to sound", "mp3"), ("extract music from video", "mp3")]:
            self.assertEqual(ask(Question(text=query), self.sam, self.db)["conversion"], target)
        pdf = convert("pdf", None, "Travel budget 3000", 0).body
        doc = convert("docx", file("budget.pdf", pdf), "", 0).body
        self.assertIn("3000", read_document(doc, "docx"))
        self.assertIn("3000", read_once(file("budget.pdf", pdf), "Travel budget?", self.sam)["reply"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    @patch.dict("os.environ", {"HR_VIDEO_URL": "", "HR_IMAGE_URL": ""})
    @patch("services.prompt_files.requests.get")
    def test_visual_prompt(self, get):
        buf = BytesIO()
        Image.new("RGB", (128, 96), "green").save(buf, "PNG")
        get.return_value.iter_content.return_value = [buf.getvalue()]
        for request, mime in [("text to image: forest", "image/jpeg"), ("text to video: forest", "video/mp4")]:
            response = prompt(request, None, False, "", self.sam, self.db)
            self.assertEqual(response.media_type, mime)
            self.assertGreater(len(response.body), 100)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_media(self):
        buf = BytesIO()
        Image.new("RGB", (128, 96), "blue").save(buf, "PNG")
        video = convert("mp4", file("a.png", buf.getvalue()), "", 0).body
        frame = convert("jpg", file("a.mp4", video), "", 2).body
        self.assertEqual(Image.open(BytesIO(frame)).size, (128, 96))
        with self.assertRaises(HTTPException):
            convert("mp3", file("a.mp4", video), "", 0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clip.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            "sine=frequency=330:duration=1", str(path)], check=True)
            self.assertGreater(len(convert("mp3", file("a.mp4", path.read_bytes()), "", 0).body), 1000)
