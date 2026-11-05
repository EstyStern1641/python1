from datetime import date, datetime
from typing import Literal, Optional

import bcrypt
import psycopg2
from fastapi import FastAPI, HTTPException
from psycopg2 import errors
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, EmailStr, Field

app = FastAPI()

# ---------- חיבור ל-PostgreSQL ----------
def get_db():
    return psycopg2.connect(
        host="localhost",
        port="5432",
        dbname="task_manager",
        user="postgres",
        password="a1b2c3d4",
    )


# ---------- גיבוב סיסמאות ----------
def hash_password(plain: str) -> str:
    # bcrypt מגביל ל-72 בייט — חותכים לפני הקריאה כדי שלא יזרוק שגיאה
    return bcrypt.hashpw(plain.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))


# ---------- מודלים ----------
class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    role: Literal["developer", "qa", "team_lead"] = "developer"
    is_active: bool = True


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
    status: Optional[str] = "todo"
    priority: Optional[str] = "medium"
    user_id: Optional[int] = None
    project_id: Optional[int] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[int] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    user_id: Optional[int] = None
    project_id: Optional[int] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[int] = None


class CommentCreate(BaseModel):
    content: str = Field(min_length=1)
    user_id: int


# ---------- רישום ----------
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
                    u.role,
                    u.is_active,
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


# ---------- משתמשים ----------
@app.post("/users", response_model=UserResponse, status_code=201)
def create_user(u: UserCreate):
    return register(u)


@app.get("/users", response_model=list[UserResponse])
def get_users():
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM users ORDER BY id")
            return cur.fetchall()
    finally:
        conn.close()


@app.get("/users/{user_id}", response_model=UserResponse)
def get_user(user_id: int):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
        if not row:
            raise HTTPException(404, "User not found")
        return row
    finally:
        conn.close()


@app.delete("/users/{user_id}")
def delete_user(user_id: int):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "User not found")
        conn.commit()
        return {"message": "User deleted"}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- פרויקטים ----------
@app.post("/projects", status_code=201)
def create_project(p: ProjectCreate):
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
def get_projects():
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM projects ORDER BY id")
            return cur.fetchall()
    finally:
        conn.close()


@app.get("/projects/{project_id}")
def get_project(project_id: int):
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
def create_task(t: TaskCreate):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """INSERT INTO tasks
                   (title, description, status, priority,
                    user_id, project_id, due_date, estimated_hours)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                (t.title, t.description, t.status, t.priority,
                 t.user_id, t.project_id, t.due_date, t.estimated_hours),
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
):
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
def get_task(task_id: int):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM tasks WHERE id = %s", (task_id,))
            row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Task not found")
        return row
    finally:
        conn.close()


@app.put("/tasks/{task_id}")
def update_task(task_id: int, t: TaskUpdate):
    fields = t.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(400, "No fields to update")

    allowed = {
        "title", "description", "status", "priority",
        "user_id", "project_id", "due_date", "estimated_hours",
    }
    if not set(fields) <= allowed:
        raise HTTPException(400, "Invalid fields")

    set_clause = ", ".join(f"{k} = %s" for k in fields)
    params = list(fields.values()) + [task_id]

    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"UPDATE tasks SET {set_clause} WHERE id = %s RETURNING *",
                params,
            )
            row = cur.fetchone()
        if not row:
            conn.rollback()
            raise HTTPException(404, "Task not found")
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.delete("/tasks/{task_id}")
def delete_task(task_id: int):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "Task not found")
        conn.commit()
        return {"message": "Task deleted"}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- תגובות למשימות ----------
@app.post("/tasks/{task_id}/comments", status_code=201)
def create_comment(task_id: int, c: CommentCreate):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT 1 FROM tasks WHERE id = %s", (task_id,))
            if not cur.fetchone():
                raise HTTPException(404, "Task not found")
            cur.execute("SELECT 1 FROM users WHERE id = %s", (c.user_id,))
            if not cur.fetchone():
                raise HTTPException(404, "User not found")
            cur.execute(
                """INSERT INTO comments (content, task_id, user_id)
                   VALUES (%s, %s, %s) RETURNING *""",
                (c.content, task_id, c.user_id),
            )
            row = cur.fetchone()
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/tasks/{task_id}/comments")
def get_task_comments(task_id: int):
    conn = get_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT 1 FROM tasks WHERE id = %s", (task_id,))
            if not cur.fetchone():
                raise HTTPException(404, "Task not found")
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
def delete_comment(comment_id: int):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM comments WHERE id = %s", (comment_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "Comment not found")
        conn.commit()
        return {"message": "Comment deleted"}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()