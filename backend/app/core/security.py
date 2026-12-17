from datetime import datetime, timedelta, timezone
from typing import Optional
from jose import JWTError, jwt
import bcrypt

from app.core.config import settings
import secrets
import logging

SECRET_KEY = settings.SECRET_KEY
if settings.HARDENED and (len(SECRET_KEY) < 32 or SECRET_KEY == "generate-a-strong-random-key-for-production"):
    raise RuntimeError("Set a unique SECRET_KEY with at least 32 characters")
if SECRET_KEY in ("", "your_secret_key_here", "generate-a-strong-random-key-for-production"):
    logging.warning("Using an ephemeral JWT key. Configure SECRET_KEY for persistent sessions.")
    SECRET_KEY = secrets.token_urlsafe(48)
ALGORITHM = settings.ALGORITHM
ACCESS_TOKEN_EXPIRE_MINUTES = settings.ACCESS_TOKEN_EXPIRE_MINUTES

def verify_password(plain_password: str, hashed_password: str) -> bool:
    if len(plain_password.encode()) > 72:
        return False
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt
