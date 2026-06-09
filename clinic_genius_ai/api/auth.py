"""
Auth endpoints — staff login (OAuth2 password flow).
Patient-facing auth is handled by VAPI + consent flow.
"""
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from services.auth import create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])


# Demo staff — in production this comes from a Staff table with bcrypt hashes
# and an IdP / SSO. Kept inline here for clarity and ease of review.
_DEMO_STAFF = {
    "admin@astreonaigroup.com": {
        "hashed_password": "$2b$12$example.not.replaced.in.dev.staff.fixtures",
        "role": "admin",
        "practice_id": None,
    },
}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = settings.jwt_expiry_minutes * 60


@router.post("/login", response_model=TokenResponse)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    # In dev mode, accept any user with password "demo" so the dashboard works.
    if settings.environment == "development" and form.password == "demo":
        token = create_access_token(subject=form.username, role="admin", practice_id=None)
        return TokenResponse(access_token=token)
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
