import os
from datetime import datetime, timedelta, timezone
from typing import Optional


from psycopg2.extras import RealDictCursor
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7

# tokenUrl מצביע על נקודת הקצה שמנפיקה את הטוקן (חשוב ל-/docs)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


def _create_token(user_id: int, role: str, token_type: str, lifetime: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),          # JWT spec: sub הוא מחרוזת
        "role": role,
        "type": token_type,           # "access" או "refresh"
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(user_id: int, role: str) -> str:
    return _create_token(user_id, role, "access",
                         timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))


def create_refresh_token(user_id: int, role: str) -> str:
    return _create_token(user_id, role, "refresh",
                         timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS))


def decode_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="טוקן לא תקין או שפג תוקפו",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload.get("type") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="סוג טוקן שגוי",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    """תלות לשימוש בכל נקודת קצה מוגנת — מחזירה את שורת המשתמש מה-DB."""
    payload = decode_token(token, "access")
    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(401, "טוקן חסר מזהה משתמש",
                            headers={"WWW-Authenticate": "Bearer"})

    from main import get_db, USER_COLUMNS  # ייבוא מאוחר כדי למנוע circular import

    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (int(user_id),))
            row = cur.fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(401, "המשתמש לא קיים", headers={"WWW-Authenticate": "Bearer"})
    if not row["is_active"]:
        raise HTTPException(403, "המשתמש אינו פעיל")
    return dict(row)