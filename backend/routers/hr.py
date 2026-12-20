from datetime import datetime, timedelta, date
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID, uuid4
from base64 import urlsafe_b64encode
from urllib.parse import urlencode
import os
import requests
from sqlalchemy import func
from typing import Literal
import re

from fastapi import APIRouter, Depends, Header, HTTPException, Form, UploadFile, Response
from sqlalchemy import LargeBinary, ForeignKey
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Text, DateTime, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sklearn.feature_extraction.text import TfidfVectorizer

from auth import hash_password
from database import Base
from models import User
from routers.auth_router import get_db, login
from schemas import LoginSchema
from services.workspace_answers import answer, sources
from services.workspace_files import convert, read_document
from services.prompt_files import intent, build_file, sheet_text
from services.workspace_memory import Turn, history, remember, related, turns

router = APIRouter(prefix="/hr")


class Ticket(Base):
    __tablename__ = "hr_sessions"
    digest = Column(String, primary_key=True)
    owner = Column(Integer, index=True)
    expires = Column(DateTime)


class Entry(Base):
    __tablename__ = "hr_entries"
    id = Column(Integer, primary_key=True)
    reference = Column(String, unique=True)
    kind = Column(String, index=True)
    author = Column(String)
    recipient = Column(String, index=True)
    body = Column(Text)
    status = Column(String)
    reviewer = Column(String)
    created = Column(DateTime, default=datetime.utcnow)


class Attachment(Base):
    __tablename__ = "hr_attachments"
    entry_id = Column(Integer, ForeignKey("hr_entries.id"), primary_key=True)
    content = Column(LargeBinary, nullable=False)


def digest(token):
    return sha256(token.encode()).hexdigest()


class WorkspaceLogin(LoginSchema):
    role: Literal["employee", "admin"] | None = None


@router.post("/login")
def sign_in(data: WorkspaceLogin, db: Session = Depends(get_db)):
    identity = login(data, db)
    # Older social signups used a predictable password. Require HR-issued credentials.
    legacy = f"SocialOAuth_{data.username}_RandomEntropyKeySecurePwd"[:72]
    if data.password.encode()[:72] == legacy.encode()[:72]:
        raise HTTPException(403, "Ask HR for a new account.")
    return issue_session(db, identity["id"], identity["role"], data.role)


def issue_session(db, owner, role, requested):
    if role not in ("admin", "employee"):
        raise HTTPException(403, "Ask HR to enable your employee access.")
    if requested and requested != role:
        raise HTTPException(403, "Choose the sign-in option assigned to your account.")
    token = token_urlsafe(32)
    now = datetime.utcnow()
    db.query(Ticket).filter(Ticket.expires <= now).delete()
    db.add(Ticket(digest=digest(token), owner=owner, expires=now + timedelta(hours=8)))
    db.commit()
    return {"token": token}


class GoogleIdentity(Base):
    __tablename__ = "hr_google_identities"
    subject = Column(String, primary_key=True)
    owner = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)


class GoogleStart(BaseModel):
    redirect: str


class GoogleCode(GoogleStart):
    recovery: bool = False
    code: str = Field(min_length=1, max_length=4096)
    verifier: str = Field(pattern=r"^[A-Za-z0-9_-]{43,128}$")
    role: Literal["admin", "employee"] | None = None


def google_config(redirect):
    origins = os.getenv("GOOGLE_FRONTEND_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173,https://relex-ai.vercel.app")
    if redirect not in {url.strip().rstrip("/") + "/oauth/callback" for url in origins.split(",")}:
        raise HTTPException(400, "This site is not configured for Google sign-in.")
    client = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if not client.endswith(".apps.googleusercontent.com") or not secret or secret.startswith("YOUR_"):
        raise HTTPException(503, "Google sign-in needs server configuration.")
    return client, secret


@router.post("/google/start")
def google_start(data: GoogleStart):
    client, _ = google_config(data.redirect)
    state, verifier = token_urlsafe(32), token_urlsafe(48)
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = urlencode(dict(client_id=client, redirect_uri=data.redirect, response_type="code",
                            scope="openid email", state=state, prompt="select_account",
                            code_challenge=challenge, code_challenge_method="S256"))
    return {"url": "https://accounts.google.com/o/oauth2/v2/auth?" + params,
            "state": state, "verifier": verifier}


@router.post("/google")
def google_login(data: GoogleCode, db: Session = Depends(get_db)):
    client, secret = google_config(data.redirect)
    try:
        token = requests.post("https://oauth2.googleapis.com/token", timeout=12,
            data=dict(client_id=client, client_secret=secret, code=data.code,
                      code_verifier=data.verifier, redirect_uri=data.redirect, grant_type="authorization_code"))
        token.raise_for_status()
        profile = requests.get("https://openidconnect.googleapis.com/v1/userinfo", timeout=12,
            headers={"Authorization": "Bearer " + token.json()["access_token"]})
        profile.raise_for_status()
        info = profile.json()
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(401, "Google sign-in failed. Please try again.") from exc
    email = (info.get("email") or "").strip().lower()
    subject = info.get("sub")
    if not subject or not email or info.get("email_verified") is not True:
        raise HTTPException(403, "Use a Google account with a verified email address.")
    link = db.get(GoogleIdentity, subject)
    if link:
        user = db.get(User, link.owner)
        if not user or user.username.lower() != email:
            raise HTTPException(403, "Ask HR to review the email on your account.")
    else:
        accounts = db.query(User).filter(func.lower(User.username) == email).limit(2).all()
        if data.recovery and (not accounts or accounts[0].role not in ("employee", "admin")):
            raise HTTPException(403, "No active account matches this Google email. Contact HR.")
        if len(accounts) > 1:
            raise HTTPException(403, "Ask HR to resolve duplicate email accounts.")
        if accounts and not (email.endswith("@gmail.com") or info.get("hd")):
            raise HTTPException(403, "Use password sign-in for this existing non-Google email address.")
        user = accounts[0] if accounts else User(username=email, password=hash_password(token_urlsafe(32)), role="user")
        if user.role == "disabled":
            raise HTTPException(403, "This account is disabled.")
        if data.role == "admin" and user.role != "admin":
            raise HTTPException(403, "This Google account does not have admin access.")
        try:
            db.add(user)
            db.flush()
            db.add(GoogleIdentity(subject=subject, owner=user.id))
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Google account already linked. Try again or contact HR.") from exc
    if data.recovery:
        return issue_recovery(db, user)
    if user.role == "user":
        return {"pending": True}
    return issue_session(db, user.id, user.role, data.role)


def current(authorization: str = Header(""), db: Session = Depends(get_db)):
    ticket = db.get(Ticket, digest(authorization.removeprefix("Bearer ")))
    if ticket and ticket.expires > datetime.utcnow():
        user = db.get(User, ticket.owner)
        if user and user.role in ("admin", "employee"):
            return user
    raise HTTPException(401, "Please sign in again.")


class Recovery(Base):
    __tablename__ = "hr_recovery"
    owner = Column(Integer, ForeignKey("users.id"), primary_key=True)
    digest = Column(String, unique=True, nullable=False)
    expires = Column(DateTime, nullable=False)
    role = Column(String, nullable=False)


def issue_recovery(db, user):
    if user.role not in ("admin", "employee"):
        raise HTTPException(403, "Contact HR to review your access.")
    code = token_urlsafe(24)
    db.merge(Recovery(owner=user.id, digest=digest(code), role=user.role,
                      expires=datetime.utcnow() + timedelta(minutes=15)))
    db.commit()
    return {"resetCode": code, "username": user.username}


class RecoveryTarget(BaseModel):
    username: str


@router.post("/recovery-code")
def recovery_code(data: RecoveryTarget, user: User = Depends(current), db: Session = Depends(get_db)):
    if user.role != "admin":
        raise HTTPException(403, "Only HR can issue employee recovery codes.")
    person = db.query(User).filter_by(username=data.username, role="employee").first()
    if not person:
        raise HTTPException(400, "Choose an active employee.")
    return issue_recovery(db, person)


class ResetPassword(RecoveryTarget):
    code: str
    password: str


@router.post("/reset-password")
def reset_password(data: ResetPassword, db: Session = Depends(get_db)):
    if len(data.password.strip()) < 10 or len(data.password.encode()) > 72:
        raise HTTPException(400, "Use at least 10 characters and at most 72 bytes for the password.")
    user = db.query(User).filter_by(username=data.username.strip()).with_for_update().first()
    if not user or user.role not in ("employee", "admin") or not db.query(Recovery).filter(
            Recovery.owner == user.id, Recovery.role == user.role,
            Recovery.digest == digest(data.code.strip()), Recovery.expires > datetime.utcnow()
    ).delete(synchronize_session=False):
        db.rollback()
        raise HTTPException(400, "Invalid or expired recovery code. Start recovery again.")
    user.password = hash_password(data.password)
    db.query(Ticket).filter_by(owner=user.id).delete()
    db.commit()
    return {"message": "Password updated. Sign in with your new password."}


@router.post("/logout")
def logout(authorization: str = Header(""), db: Session = Depends(get_db)):
    db.query(Ticket).filter_by(digest=digest(authorization.removeprefix("Bearer "))).delete()
    db.commit()


def visible(db, user):
    query = db.query(Entry)
    if user.role != "admin":
        query = query.filter(or_(Entry.recipient == user.username, Entry.recipient.is_(None)))
    return query.order_by(Entry.id.desc())


@router.post("/files")
def upload(file: UploadFile, target: str = Form(""), user: User = Depends(current),
           db: Session = Depends(get_db)):
    recipient = user.username
    if user.role == "admin":
        person = db.query(User).filter_by(username=target).first()
        if not person or person.role not in ("admin", "employee"):
            raise HTTPException(400, "Choose an active account.")
        recipient = person.username
    name = file.filename or ""
    if not re.fullmatch(r"[\w ()+.-]{1,150}\.(pdf|png|jpe?g|txt|docx)", name, re.I):
        raise HTTPException(400, "Use a short PDF, DOCX, PNG, JPG or TXT filename with letters, numbers, spaces, dots, parentheses, + or -.")
    limit = 5 * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, "Choose a file up to 5 MB.")
    signature = {"pdf": b"%PDF-", "docx": b"PK\x03\x04", "png": b"\x89PNG\r\n\x1a\n",
                 "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff"}.get(name.split(".")[-1].lower())
    if not content or (signature and not content.startswith(signature)) or (
            not signature and (b"\0" in content or content.decode("utf8", "ignore").encode() != content)):
        raise HTTPException(400, "Choose a non-empty file matching its extension. Text must be UTF-8.")
    entry = Entry(reference=str(uuid4()), kind="Upload", author=user.username,
                  recipient=recipient, body=name, status="Shared")
    db.add(entry)
    db.flush()
    db.add(Attachment(entry_id=entry.id, content=content))
    db.commit()
    return {"message": f"Uploaded {name}."}


@router.get("/files/{entry_id}")
def download(entry_id: int, user: User = Depends(current), db: Session = Depends(get_db)):
    entry = visible(db, user).filter_by(id=entry_id, kind="Upload").first()
    attachment = db.get(Attachment, entry_id) if entry else None
    if not attachment:
        raise HTTPException(404, "File unavailable.")
    return Response(attachment.content, media_type="application/octet-stream",
                    headers={"Cache-Control": "no-store", "Content-Disposition": "attachment",
                             "X-Content-Type-Options": "nosniff"})


@router.get("/workspace")
def workspace(user: User = Depends(current), db: Session = Depends(get_db)):
    people = db.query(User).order_by(User.username).all() if user.role == "admin" else [user]
    return dict(name=user.username, role=user.role, memory=history(db, user),
                people=[dict(name=p.username, role=p.role) for p in people],
                entries=visible(db, user).all())


@router.get("/memory")
def older_memory(before: int, user: User = Depends(current), db: Session = Depends(get_db)):
    return history(db, user, before)


@router.post("/memory/clear")
def clear_memory(user: User = Depends(current), db: Session = Depends(get_db)):
    db.query(Turn).filter_by(owner=user.id).delete()
    db.commit()
    return {"items": [], "more": False}


# Each phrase is a labelled example. Fit a small local nearest-neighbour intent model.
examples = {
    "Create employee": "add a user|onboard a new hire|create account|register employee",
    "Manage access": "change role|disable account|grant admin permissions|enable employee|suspend user",
    "Offer letter": "issue an offer|draft job offer letter",
    "Appointment letter": "appointment letter|appoint someone",
    "Job confirmation": "employment confirmation|confirm probation|job confirmation letter",
    "Payslip": "salary slip|payroll|publish payslip|salary statement",
    "Announcement": "broadcast news|announce to everyone|company announcement",
    "Publish policy": "add company policy|publish policy|update handbook",
    "Leave": "apply for leave|request time off|vacation|sick day",
    "Check in": "clock in|check in|start work",
    "Check out": "clock out|check out|end shift",
    "Message": "contact HR|send message|talk to human resources|write to employee",
    "Requests": "approve leave|review requests|approve request|reject leave|pending approvals|track leave status",
    "Attendance": "show attendance|timesheet|hours worked",
    "Documents": "download letters|show my documents|view payslips",
    "Policies": "company rules|read handbook|policy",
    "Inbox": "show announcements|my messages|inbox",
    "People": "list employees|staff directory|my profile",
}
labels, phrases = zip(*[(label, phrase) for label, group in examples.items()
                        for phrase in [label, *group.split("|")]])
encoder = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
vectors = encoder.fit_transform(phrases)
restricted = {"Create employee", "Manage access", "Offer letter", "Appointment letter", "Job confirmation", "Payslip", "Announcement", "Publish policy"}
documents = {"Offer letter", "Appointment letter", "Job confirmation", "Payslip"}


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    document: int | None = None
    history: list[str] = Field(default_factory=list, max_length=3)
    chat: bool = False


@router.post("/convert")
def conversion(target: str = Form(...), file: UploadFile | None = None,
               text: str = Form(""), seconds: float = Form(0, ge=0, le=86400),
               user: User = Depends(current)):
    return convert(target, file, text, seconds)


@router.post("/read")
def read_once(file: UploadFile, text: str = Form(..., max_length=4000), user: User = Depends(current)):
    content = file.file.read(5000001)
    if len(content) > 5000000:
        raise HTTPException(413, "Use a document up to 5 MB.")
    try:
        ext = (file.filename or "").split(".")[-1].lower()
        body = sheet_text(content) if ext == "xlsx" else read_document(content, "txt" if ext == "csv" else ext)
        if not body.strip():
            raise ValueError()
    except Exception as exc:
        raise HTTPException(400, "Use TXT, DOCX, CSV, XLSX or an unlocked PDF with selectable text (up to 150 pages).") from exc
    return {"reply": answer(text, [(file.filename, body, None)], required=True)}


@router.post("/prompt")
def prompt(text: str = Form(..., max_length=100000), file: UploadFile | None = None,
           chat: bool = Form(False), previous: str = Form(""),
           user: User = Depends(current), db: Session = Depends(get_db)):
    target, content = intent(text.strip())
    if target:
        result = build_file(target, content, file, text)
        saved = remember(db, user, text, {"reply": f"Created a {target.upper()} file. Downloads are session-only."}, "notice")
        result.headers["X-Turn-Id"] = str(saved["turnId"])
        return result
    if file:
        share = re.fullmatch(r"(?:upload|share|send)(?: this| file| document)* to (.+)", text.strip(), re.I)
        if share:
            recipient = share[1].strip()
            if user.role != "admin" and recipient.lower() != "hr":
                raise HTTPException(400, "Employees can share documents with HR only.")
            saved = upload(file, recipient, user, db)
            return remember(db, user, text, {"reply": saved["message"], "action": "Documents", "saved": True}, "notice")
        return remember(db, user, text, read_once(file, text, user))
    if len(text) > 4000:
        raise HTTPException(400, "For longer text, start with a format such as ‘Create PDF:’ or attach a file.")
    selected = re.search(r"\b(?:document|file|payslip|upload)\s*#(\d+)", text, re.I)
    return ask(Question(text=text, chat=chat, history=[previous] if previous else [],
                        document=int(selected[1]) if selected else None), user, db)


@router.post("/ask")
def ask(question: Question, user: User = Depends(current), db: Session = Depends(get_db)):
    result = respond(question, user, db)
    return remember(db, user, question.text, result, "notice" if result.get("action") else "record")


def respond(question, user, db):
    text = question.text.strip().lower()
    scores = (vectors @ encoder.transform([text]).T).toarray().ravel()
    action = labels[scores.argmax()]
    admin = user.role == "admin"
    if not question.document and re.search(r"\b(convert|cvert|extract|turn|make|create|to|into)\b", text):
        for pattern, target in [(r"docx?|word", "docx"), (r"pdf", "pdf"), (r"video|mp4", "mp4"),
                                (r"image|frame|photo|jpg|jpeg", "jpg"), (r"sound|music|audio|mp3", "mp3")]:
            if re.search(r"\b(?:into|to|as|extract|make|create)\s+(?:an? |the )?(?:" + pattern + r")\b", text):
                return {"conversion": target, "reply": "Choose the source below to create a " + target.upper() + " file."}
    command = text in (p.lower() for p in phrases) or re.match(
        r"^(?:please )?(?:add|issue|create|publish|approve|reject|review|manage|send|request|apply|check|clock|show|open|view|download|draft|write|disable|enable|grant|register|contact|message|announce|update)\b", text)
    lookup = re.search(r"\b(salary|net pay|gross pay|compensation|ctc|earnings|deductions|bonus)\b", text)
    memory, followup = (None, False) if question.document else related(db, user, text)
    if question.chat or question.document or (memory and followup) or (lookup and not (admin and action == "Payslip" and command)) or not command or scores.max() < .24:
        previous = memory.question[:1000] if memory and followup and memory.kind == "record" else ""
        records = sources(db, user, previous + " " + text, visible(db, user), Entry, Attachment, question.document)
        result = {}
        result["reply"] = answer(question.text, records, bool(question.document), memory=memory, metadata=result)
        return result
    if re.search(r"\b(policy|policies|rules|entitled|how many|allowed|handbook)\b", text) and not (
            admin and re.search(r"\b(add|publish|update)\b", text)):
        policies = visible(db, user).filter_by(kind="Publish policy").all()
        if policies:
            corpus = [p.body for p in policies]
            matrix = TfidfVectorizer(analyzer="char_wb",
                                     ngram_range=(3, 5)).fit_transform(corpus + [text])
            matches = (matrix[:-1] @ matrix[-1].T).toarray().ravel()
            if matches.max() > 0.08:
                policy = policies[matches.argmax()]
                return dict(action="Policies", reply=f"Closest published policy · #{policy.id}\n{policy.body}")
        return dict(action="Policies", reply="I couldn't match a policy. Send HR a message for clarification.")
    if scores.max() < .24:
        return dict(reply="Try a task such as “check in”, “show documents” or “message HR”.")
    if re.search(r"\b(approve|reject|decline|approvals|pending)\b", text):
        action = "Requests"
    if action in documents and (not admin or re.search(r"\b(my|view|show|download)\b", text)):
        action = "Documents"
    if action == "Announcement" and not admin:
        action = "Inbox"
    if action in restricted and not admin:
        raise HTTPException(403, "Only HR can perform this task.")
    target = None
    if admin:
        names = [p.username for p in db.query(User) if
                 re.search(r"(?<!\w)" + re.escape(p.username.lower()) + r"(?!\w)", text)]
        if len(names) == 1:
            target = names[0]
    return dict(action=action, target=target, reply=f"I opened {action.lower()} for you.")


class Task(BaseModel):
    reference: UUID
    kind: str
    target: str = ""
    password: str = ""
    body: str = Field(default="", max_length=12000)
    start: str = ""
    end: str = ""
    role: str = "employee"


@router.post("/task")
def execute(task: Task, user: User = Depends(current), db: Session = Depends(get_db)):
    kind = task.kind
    admin = user.role == "admin"
    if kind not in restricted | {"Message", "Leave", "Check in", "Check out"} or (
            kind in restricted and not admin):
        raise HTTPException(403, "This action is unavailable.")
    ref = str(task.reference)
    if db.query(Entry).filter_by(reference=ref, author=user.username).first():
        return {"message": "Already saved."}
    recipient = user.username
    body = task.body.strip()
    status = "Delivered"
    if kind in documents | {"Manage access"} or (kind == "Message" and admin):
        person = db.query(User).filter_by(username=task.target).with_for_update().first()
        if not person or (kind != "Manage access" and person.role not in ("admin", "employee")):
            raise HTTPException(400, "Choose an active account.")
        recipient = person.username
    if kind == "Create employee":
        recipient = task.target.strip()
        if not re.fullmatch(r"[\w.@+-]{2,100}", recipient) or not 10 <= len(task.password.encode()) <= 72:
            raise HTTPException(400, "Enter a valid username and a password of 10–72 bytes.")
        db.add(User(username=recipient, password=hash_password(task.password), role="employee"))
        body = body or "Welcome! Your employee account is active."
    elif kind == "Manage access":
        if person.id == user.id or task.role not in ("admin", "employee", "disabled"):
            raise HTTPException(400, "Choose another account and a valid role.")
        person.role = task.role
        db.query(Recovery).filter_by(owner=person.id).delete()
        db.query(Ticket).filter_by(owner=person.id).delete()
        body = f"Access changed to {task.role}"
    elif kind in ("Announcement", "Publish policy"):
        recipient = None
    elif kind == "Leave":
        try:
            start, end = date.fromisoformat(task.start), date.fromisoformat(task.end)
            if end < start:
                raise ValueError
        except ValueError:
            raise HTTPException(400, "Select a valid date range.")
        status = "Pending"
        body = f"{start} to {end}\n{body}"
    elif kind in ("Check in", "Check out"):
        db.query(User).filter_by(id=user.id).with_for_update().one()
        last = db.query(Entry).filter(Entry.recipient == recipient,
                                     Entry.kind.in_(["Check in", "Check out"])).order_by(Entry.id.desc()).first()
        if bool(last and last.kind == "Check in") == (kind == "Check in"):
            raise HTTPException(409, "Check your latest attendance entry.")
        body = kind
        status = "Recorded"
    if not body:
        raise HTTPException(400, "Enter the details before sending.")
    db.add(Entry(reference=ref, author=user.username, recipient=recipient,
                 kind=kind, body=body, status=status))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Account or transaction already exists.")
    return {"message": f"{kind} saved."}


@router.post("/review/{entry_id}/{decision}")
def review(entry_id: int, decision: str, user: User = Depends(current), db: Session = Depends(get_db)):
    if user.role != "admin" or decision not in ("Approved", "Declined"):
        raise HTTPException(403, "HR approval required.")
    changed = db.query(Entry).filter(Entry.id == entry_id, Entry.kind == "Leave",
                                     Entry.status == "Pending", Entry.author != user.username).update(
        {"status": decision, "reviewer": user.username})
    if not changed:
        raise HTTPException(409, "Request unavailable for review.")
    db.commit()
    return {"message": decision}
