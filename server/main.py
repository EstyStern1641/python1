import os
from datetime import date, datetime
from typing import Literal, Optional
from fastapi.middleware.cors import CORSMiddleware
import bcrypt
import psycopg2
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import OAuth2PasswordRequestForm
from psycopg2 import errors
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, EmailStr, Field

load_dotenv()

from security import create_access_token, create_refresh_token, decode_token, get_current_user


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# העמודות שמותר להחזיר ללקוח — בכוונה בלי password_hash
USER_COLUMNS = "id, name, email, role, is_active, created_at"

TaskStatus = Literal["todo", "in_progress", "done"]
TaskPriority = Literal["low", "medium", "high"]

# ---------- מודלים ----------
class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)



class UserResponse(BaseModel):
    """מבנה התשובה ללקוח — בכוונה ללא password_hash."""
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    created_at: Optional[datetime] = None


class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = None


class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    status: TaskStatus = "todo"
    priority: TaskPriority = "medium"
    user_id: Optional[int] = None
    project_id: Optional[int] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[int] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[TaskStatus] = None
    priority: Optional[TaskPriority] = None
    user_id: Optional[int] = None
    project_id: Optional[int] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[int] = None


class CommentCreate(BaseModel):
    """user_id הוסר במכוון — נלקח מהטוקן, לא מהלקוח."""
    content: str = Field(min_length=1)


# ---------- חיבור ל-PostgreSQL ----------
def get_db():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "task_manager"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )


# ---------- גיבוב סיסמאות ----------
def hash_password(plain: str) -> str:
    # bcrypt מגביל ל-72 בייט — חותכים לפני הקריאה כדי שלא יזרוק שגיאה
    return bcrypt.hashpw(plain.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))
    except (ValueError, TypeError):
        # hash פגום או בפורמט לא נתמך — מתנהגים כסיסמה שגויה, לא כקריסה
        return False


def require_admin(current: dict) -> None:
    if current["role"] != "admin":
        raise HTTPException(status_code=403, detail="אין הרשאה לפעולה זו")
def can_see_all(current: dict) -> bool:
    """מנהל ומזכיר רואים את כל הנתונים."""
    return current["role"] in ("admin", "secretary")


def require_not_secretary(current: dict) -> None:
    """מזכיר רשאי רק לקרוא: חוסמים כל פעולת כתיבה."""
    if current["role"] == "secretary":
        raise HTTPException(status_code=403, detail="למזכיר יש הרשאת קריאה בלבד")

# ---------- רישום והתחברות (פתוחים בכוונה) ----------
@app.post("/register", response_model=UserResponse, status_code=201)
def register(u: UserCreate):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """INSERT INTO users (name, email, role, is_active, password_hash)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id, name, email, role, is_active, created_at""",
                (

                        u.name,
                        u.email,
                        "user",
                        True,
                        hash_password(u.password),
                ),
            )
            row = cur.fetchone()
        conn.commit()
        return row
    except errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(status_code=409, detail="כתובת המייל כבר רשומה במערכת")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends()):
    # OAuth2PasswordRequestForm שולח username + password ב-form-data
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, role, is_active, password_hash FROM users WHERE lower(email) = lower(%s)",                (form.username,),
            )
            row = cur.fetchone()
    finally:
        conn.close()

    # אותה הודעה גם אם המייל לא קיים וגם אם הסיסמה שגויה — לא לחשוף מי רשום
    if not row or not verify_password(form.password, row["password_hash"]):
        raise HTTPException(
            status_code=401,
            detail="פרטי התחברות שגויים",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not row["is_active"]:
        raise HTTPException(403, "המשתמש אינו פעיל")

    return {
        "access_token": create_access_token(row["id"], row["role"]),
        "refresh_token": create_refresh_token(row["id"], row["role"]),
        "token_type": "bearer",
    }


@app.post("/refresh", response_model=Token)
def refresh(body: RefreshRequest):
    # בלי get_current_user: הקליינט קורא לכאן בדיוק כשה-access token פג
    payload = decode_token(body.refresh_token, "refresh")

    # קוראים מחדש מה-DB: אם התפקיד השתנה או שהמשתמש הושבת — זה ייקלט כאן
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, role, is_active FROM users WHERE id = %s",
                (int(payload["sub"]),),
            )
            row = cur.fetchone()
    finally:
        conn.close()

    if not row or not row["is_active"]:
        raise HTTPException(
            status_code=401,
            detail="המשתמש אינו קיים או אינו פעיל",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {
        "access_token": create_access_token(row["id"], row["role"]),
        "refresh_token": create_refresh_token(row["id"], row["role"]),
        "token_type": "bearer",
    }


@app.get("/me", response_model=UserResponse)
def get_me(current=Depends(get_current_user)):
    """המשתמש המחובר — הקליינט משתמש בזה כדי לדעת מי מחובר ומה התפקיד שלו."""
    return current


# ---------- משתמשים ----------
@app.get("/users", response_model=list[UserResponse])
def get_users(current=Depends(get_current_user)):
    if not can_see_all(current):
        raise HTTPException(status_code=403, detail="אין הרשאה לפעולה זו")
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users ORDER BY id")
            return cur.fetchall()
    finally:
        conn.close()


@app.get("/users/{user_id}", response_model=UserResponse)
def get_user(user_id: int, current=Depends(get_current_user)):
    # ראש צוות רואה כל משתמש; אחר רואה רק את עצמו
    if not can_see_all(current) and current["id"] != user_id:
        raise HTTPException(status_code=403, detail="אין הרשאה לצפות במשתמש אחר")
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
        if not row:
            raise HTTPException(404, "User not found")
        return row
    finally:
        conn.close()


@app.delete("/users/{user_id}")
def delete_user(user_id: int, current=Depends(get_current_user)):
    require_admin(current)
    if current["id"] == user_id:
        raise HTTPException(status_code=400, detail="לא ניתן למחוק את החשבון של עצמך")
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "User not found")
        conn.commit()
        return {"message": "User deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- פרויקטים ----------
@app.post("/projects", status_code=201)
def create_project(p: ProjectCreate, current=Depends(get_current_user)):
    require_admin(current)
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """INSERT INTO projects (name, description)
                   VALUES (%s, %s) RETURNING *""",
                (p.name, p.description),
            )
            row = cur.fetchone()
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/projects")
def get_projects(current=Depends(get_current_user)):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM projects ORDER BY id")
            return cur.fetchall()
    finally:
        conn.close()


@app.get("/projects/{project_id}")
def get_project(project_id: int, current=Depends(get_current_user)):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM projects WHERE id = %s", (project_id,))
            row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Project not found")
        return row
    finally:
        conn.close()


# ---------- משימות ----------
@app.post("/tasks", status_code=201)
def create_task(t: TaskCreate, current=Depends(get_current_user)):
    require_not_secretary(current)
    # מפתח/בדיקה לא משייכים משימה לאחר; ראש צוות כן
    if current["role"] != "admin":
        if t.user_id is not None and t.user_id != current["id"]:
            raise HTTPException(status_code=403, detail="אין הרשאה לשייך משימה למשתמש אחר")
        assigned_user_id = current["id"]
    else:
        assigned_user_id = t.user_id

    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """INSERT INTO tasks
                   (title, description, status, priority,
                    user_id, project_id, due_date, estimated_hours)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                (t.title, t.description, t.status, t.priority,
                 assigned_user_id, t.project_id, t.due_date, t.estimated_hours),
            )
            row = cur.fetchone()
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/tasks")
def get_tasks(
    project_id: Optional[int] = None,
    user_id: Optional[int] = None,
    status: Optional[str] = None,
    current=Depends(get_current_user),
):
    # מי שאינו ראש צוות רואה רק את המשימות שלו
    if not can_see_all(current):
        user_id = current["id"]

    sql = "SELECT * FROM tasks WHERE 1=1"
    params = []
    if project_id:
        sql += " AND project_id = %s"
        params.append(project_id)
    if user_id:
        sql += " AND user_id = %s"
        params.append(user_id)
    if status:
        sql += " AND status = %s"
        params.append(status)
    sql += " ORDER BY id"
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()


@app.get("/tasks/{task_id}")
def get_task(task_id: int, current=Depends(get_current_user)):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM tasks WHERE id = %s", (task_id,))
            row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Task not found")
        if not can_see_all(current) and row["user_id"] != current["id"]:
            raise HTTPException(status_code=403, detail="אין הרשאה לצפות במשימה זו")
        return row
    finally:
        conn.close()


@app.put("/tasks/{task_id}")
def update_task(task_id: int, t: TaskUpdate, current=Depends(get_current_user)):
    require_not_secretary(current)
    fields = t.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(400, "No fields to update")

    allowed = {
        "title", "description", "status", "priority",
        "user_id", "project_id", "due_date", "estimated_hours",
    }
    if not set(fields) <= allowed:
        raise HTTPException(400, "Invalid fields")

    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # בדיקת בעלות לפני העדכון
            cur.execute("SELECT user_id FROM tasks WHERE id = %s", (task_id,))
            existing = cur.fetchone()
            if not existing:
                raise HTTPException(404, "Task not found")
            if current["role"] != "admin" and existing["user_id"] != current["id"]:
                raise HTTPException(status_code=403, detail="אין הרשאה לעדכן משימה זו")

            # רק ראש צוות רשאי להעביר משימה למשתמש אחר
            if "user_id" in fields and current["role"] != "admin":
                if fields["user_id"] != current["id"]:
                    raise HTTPException(403, "אין הרשאה לשייך משימה למשתמש אחר")

            set_clause = ", ".join(f"{k} = %s" for k in fields)
            params = list(fields.values()) + [task_id]
            cur.execute(
                f"UPDATE tasks SET {set_clause} WHERE id = %s RETURNING *",
                params,
            )
            row = cur.fetchone()
        conn.commit()
        return row
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.delete("/tasks/{task_id}")
def delete_task(task_id: int, current=Depends(get_current_user)):
    require_not_secretary(current)
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT user_id FROM tasks WHERE id = %s", (task_id,))
            existing = cur.fetchone()
            if not existing:
                raise HTTPException(404, "Task not found")
            if current["role"] != "admin" and existing["user_id"] != current["id"]:
                raise HTTPException(status_code=403, detail="אין הרשאה למחוק משימה זו")
            cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        conn.commit()
        return {"message": "Task deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.post("/tasks/{task_id}/comments", status_code=201)
def create_comment(task_id: int, c: CommentCreate, current=Depends(get_current_user)):
    require_not_secretary(current)
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT user_id FROM tasks WHERE id = %s", (task_id,))
            task = cur.fetchone()
            if not task:
                raise HTTPException(404, "Task not found")
            if current["role"] != "admin" and task["user_id"] != current["id"]:
                raise HTTPException(status_code=403, detail="אין הרשאה להגיב על משימה זו")
            cur.execute(
                """INSERT INTO comments (content, task_id, user_id)
                   VALUES (%s, %s, %s) RETURNING *""",
                (c.content, task_id, current["id"]),  # user_id מהטוקן
            )
            row = cur.fetchone()
        conn.commit()
        return row
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

@app.get("/tasks/{task_id}/comments")
def get_task_comments(task_id: int, current=Depends(get_current_user)):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT user_id FROM tasks WHERE id = %s", (task_id,))
            task = cur.fetchone()
            if not task:
                raise HTTPException(404, "Task not found")
            if not can_see_all(current) and task["user_id"] != current["id"]:
                raise HTTPException(status_code=403, detail="אין הרשאה לצפות בתגובות של משימה זו")
            cur.execute(
                """SELECT c.*, u.name AS user_name
                   FROM comments c
                   JOIN users u ON u.id = c.user_id
                   WHERE c.task_id = %s
                   ORDER BY c.created_at""",
                (task_id,),
            )
            return cur.fetchall()
    finally:
        conn.close()


@app.delete("/comments/{comment_id}")
def delete_comment(comment_id: int, current=Depends(get_current_user)):
    require_not_secretary(current)
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT user_id FROM comments WHERE id = %s", (comment_id,))
            existing = cur.fetchone()
            if not existing:
                raise HTTPException(404, "Comment not found")
            # הכותב או ראש צוות
            if current["role"] != "admin" and existing["user_id"] != current["id"]:
                raise HTTPException(status_code=403, detail="אין הרשאה למחוק תגובה זו")
            cur.execute("DELETE FROM comments WHERE id = %s", (comment_id,))
        conn.commit()
        return {"message": "Comment deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()