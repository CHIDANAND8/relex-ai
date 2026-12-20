from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from passlib.exc import UnknownHashError
import os
import requests
from secrets import token_urlsafe
from pydantic import BaseModel

from database import SessionLocal
from models import User
from schemas import LoginSchema
from services.notification_service import notification_manager
from auth import hash_password, verify_password

router = APIRouter(prefix="/auth")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# =========================
# SIGNUP
# =========================
@router.post("/signup")
def signup(data: dict, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):

    username = data.get("username")
    password = data.get("password")
    if not isinstance(username, str) or not 2 <= len(username.strip()) <= 100:
        raise HTTPException(400, "Enter a username or email with 2 to 100 characters.")
    if not isinstance(password, str) or len(password.strip()) < 10 or len(password.encode()) > 72:
        raise HTTPException(400, "Use at least 10 characters and at most 72 bytes for the password.")
    user = User(
        username=username.strip(),
        password=hash_password(password),
        role="user"
    )

    db.add(user)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Username already exists"
        )

    background_tasks.add_task(notification_manager.broadcast, {
        "type": "USER_SIGNUP",
        "message": "A new account is awaiting access in People.",
    })
    return {"message": "Signup successful"}


# =========================
# LOGIN
# =========================
@router.post("/login")
def login(data: LoginSchema, db: Session = Depends(get_db)):

    user = db.query(User).filter(
        User.username == data.username
    ).first()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials"
        )

    try:
        valid = verify_password(
            data.password,
            user.password
        )
    except UnknownHashError:
        valid = False

    if not valid or user.role == "disabled":
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials"
        )

    return {
        "id": user.id,
        "username": user.username,
        "role": user.role
    }



# =========================
# SOCIAL OAUTH CALLBACK
# =========================
class OAuthRequest(BaseModel):
    provider: str
    code: str
    redirectUri: str = "http://localhost:3000/oauth/callback"

@router.post("/oauth-callback")
def oauth_callback(data: OAuthRequest, db: Session = Depends(get_db)):
    if data.provider.lower() != "facebook" or data.code.startswith("mock_"):
        raise HTTPException(400, "Start Google sign-in from the workspace.")
    if not os.getenv("FACEBOOK_CLIENT_ID") or not os.getenv("FACEBOOK_CLIENT_SECRET"):
        raise HTTPException(503, "Provider unavailable.")
    provider = "facebook"
    code = data.code
    facebook_client_id = os.getenv("FACEBOOK_CLIENT_ID")
    facebook_client_secret = os.getenv("FACEBOOK_CLIENT_SECRET")
    try:
        # Exchange token
        tok_res = requests.get(
            "https://graph.facebook.com/v12.0/oauth/access_token",
            params={
                "client_id": facebook_client_id,
                "client_secret": facebook_client_secret,
                "redirect_uri": data.redirectUri,
                "code": code
            },
            timeout=10
        )
        tok_data = tok_res.json()
        
        if tok_res.status_code != 200 or "access_token" not in tok_data:
            err_desc = tok_data.get("error", {}).get("message") if isinstance(tok_data.get("error"), dict) else "Facebook OAuth exchange failed"
            print(f"[Facebook OAuth] Token exchange error: {err_desc}")
            raise HTTPException(status_code=400, detail=f"Facebook OAuth Error: {err_desc}")
        
        access_token = tok_data.get("access_token")

        # Fetch profile
        prof_res = requests.get(
            "https://graph.facebook.com/me",
            params={
                "access_token": access_token,
                "fields": "id,name,email"
            },
            timeout=10
        )
        prof_data = prof_res.json()
        email = prof_data.get("email") or f"fb_{prof_data.get('id')}@facebook.com"
        name = prof_data.get("name") or (email.split("@")[0] if email else "Facebook User")
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(400, "Facebook sign-in failed.") from exc

    if not email:
        raise HTTPException(status_code=400, detail="Could not retrieve email from provider")

    # Find or auto-register user in DB
    user = db.query(User).filter(User.username == email).first()
    is_new_user = False
    if not user:
        user = User(
            username=email,
            password=hash_password(token_urlsafe(32)),
            role="user"
        )
        db.add(user)
        try:
            db.commit()
            db.refresh(user)
            is_new_user = True
        except IntegrityError:
            db.rollback()
            user = db.query(User).filter(User.username == email).first()

    if is_new_user and user:
        # Broadcast user registration event to admin dashboards
        try:
            from services.notification_service import notification_manager
            import asyncio
            loop = asyncio.get_event_loop()
            event_payload = {
                "type": "USER_SIGNUP",
                "message": f"New user signed up via {provider.capitalize()}: {user.username}",
                "data": {
                    "username": user.username,
                    "role": user.role
                }
            }
            if loop.is_running():
                loop.create_task(notification_manager.broadcast(event_payload))
            else:
                loop.run_until_complete(notification_manager.broadcast(event_payload))
        except Exception as ws_err:
            print("Failed to broadcast social signup notification:", ws_err)
        
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "name": name,
        "provider": provider
    }


