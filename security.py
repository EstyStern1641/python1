import os
from datetime import datetime, timedelta, timezone
from typing import Optional


from psycopg2.extras import RealDictCursor
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

# tokenUrl מצביע על נקודת הקצה שמנפיקה את הטוקן (חשוב ל-/docs)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


def create_access_token(user_id: int, role: str,
                        expires_minutes: int = ACCESS_TOKEN_EXPIRE_MINUTES) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),          # JWT spec: sub הוא מחרוזת
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="טוקן לא תקין או שפג תוקפו",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    """תלות לשימוש בכל נקודת קצה מוגנת — מחזירה את שורת המשתמש מה-DB."""
    payload = decode_access_token(token)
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