from datetime import date, datetime, timedelta
import os
import re

import requests
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Column, Integer, ForeignKey, JSON, String, DateTime
from sqlalchemy.orm import Session

from auth import hash_password, verify_password
from database import Base
from models import User
from routers.hr import current, digest, get_db, Ticket, Recovery

router = APIRouter(prefix="/hr")


class Profile(Base):
    __tablename__ = "hr_profiles"
    owner = Column(Integer, ForeignKey("users.id"), primary_key=True)
    details = Column(JSON, nullable=False)
    verified_phone = Column(String)
    sent_at = Column(DateTime)
    challenge = Column(String)


class Details(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_max_length=200)
    name: str = ""
    dob: str = ""
    phone: str = ""
    email: str = ""
    city: str = ""
    address: str = ""
    education: str = ""
    institution: str = ""
    graduation: str = ""
    department: str = ""
    title: str = ""
    skills: str = ""
    emergency_name: str = ""
    emergency_phone: str = ""
    confirmed: bool


def sms_settings():
    return tuple(os.getenv(k, "").strip() for k in
                 ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID"))


def snapshot(row):
    details = row.details if row else {}
    return {"details": details, "sms": all(sms_settings()),
            "verified": bool(row and row.verified_phone and row.verified_phone == details.get("phone"))}


@router.get("/profile")
def profile(user: User = Depends(current), db: Session = Depends(get_db)):
    return snapshot(db.get(Profile, user.id))


@router.post("/profile")
def save_profile(data: Details, user: User = Depends(current), db: Session = Depends(get_db)):
    if not data.confirmed:
        raise HTTPException(400, "Confirm that you reviewed your details.")
    values = data.model_dump(exclude={"confirmed"})
    today = date.today()
    if data.dob:
        try:
            born = date.fromisoformat(data.dob)
        except ValueError:
            raise HTTPException(400, "Enter a valid date of birth.")
        if born > today or today.year - born.year > 125:
            raise HTTPException(400, "Check your date of birth.")
        values["dob"] = born.isoformat()
    if data.graduation and (not re.fullmatch(r"[0-9]{4}", data.graduation) or
                            not 1900 <= int(data.graduation) <= today.year + 15 or
                            (data.dob and int(data.graduation) < born.year)):
        raise HTTPException(400, "Check the graduation year.")
    if data.email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", data.email):
        raise HTTPException(400, "Check the contact email.")
    for field in ("phone", "emergency_phone"):
        value = re.sub(r"[\s()-]", "", values[field])
        if values[field] and not re.fullmatch(r"\+[1-9][0-9]{7,14}", value):
            raise HTTPException(400, "Enter a phone number with country code, for example +91 followed by 10 digits.")
        if value.startswith("+91") and len(value) != 13:
            raise HTTPException(400, "Indian phone numbers need 10 digits after +91.")
        values[field] = value
    row = db.get(Profile, user.id) or Profile(owner=user.id, details={})
    if row.details.get("phone") != values["phone"]:
        row.verified_phone = row.challenge = None
    row.details = values
    db.add(row)
    db.commit()
    return snapshot(row)


class Verification(BaseModel):
    code: str = ""


@router.post("/profile/verify")
def verify_mobile(data: Verification, user: User = Depends(current), db: Session = Depends(get_db)):
    sid, token, service = sms_settings()
    if not all((sid, token, service)):
        raise HTTPException(503, "SMS verification is not configured.")
    row = db.get(Profile, user.id)
    number = row.details.get("phone") if row else None
    if not number:
        raise HTTPException(400, "Save your mobile number first.")
    url = f"https://verify.twilio.com/v2/Services/{service}/"
    if data.code:
        if not row.challenge or not re.fullmatch(r"[0-9]{4,10}", data.code):
            raise HTTPException(400, "Request a code and enter the digits from the text message.")
        endpoint, payload = "VerificationCheck", {"VerificationSid": row.challenge, "Code": data.code}
    else:
        if row.sent_at and datetime.utcnow() - row.sent_at < timedelta(seconds=60):
            raise HTTPException(429, "Wait one minute before requesting another code.")
        row.sent_at = datetime.utcnow()
        db.commit()
        endpoint, payload = "Verifications", {"To": number, "Channel": "sms"}
    try:
        response = requests.post(url + endpoint, auth=(sid, token), data=payload, timeout=12)
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(400, "SMS verification failed. Try again or request a fresh code.") from exc
    db.refresh(row)
    if row.details.get("phone") != number or result.get("to") != number:
        raise HTTPException(400, "The number changed. Request another code.")
    if data.code:
        if result.get("status") != "approved" or row.challenge != payload["VerificationSid"]:
            raise HTTPException(400, "Incorrect or expired verification code.")
        row.verified_phone, row.challenge = number, None
    else:
        row.challenge = result.get("sid")
    db.commit()
    return snapshot(row)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


@router.post("/profile/password")
def change_password(data: PasswordChange, authorization: str = Header(""),
                    user: User = Depends(current), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password):
        raise HTTPException(400, "Current password is incorrect.")
    password = data.new_password
    if len(password.strip()) < 10 or len(password.encode()) > 72:
        raise HTTPException(400, "Use at least 10 characters and at most 72 bytes.")
    if verify_password(password, user.password):
        raise HTTPException(400, "Choose a different password.")
    user.password = hash_password(password)
    keep = digest(authorization.removeprefix("Bearer "))
    db.query(Ticket).filter(Ticket.owner == user.id, Ticket.digest != keep).delete()
    db.query(Recovery).filter_by(owner=user.id).delete()
    db.commit()
    return {"message": "Password changed. Other workspace sessions were signed out."}
