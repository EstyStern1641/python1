# מנהל משימות: FastAPI + PostgreSQL

API לניהול משתמשים, פרויקטים, משימות ותגובות.
כולל הרשמה והתחברות (סיסמאות מגובבות עם bcrypt), הרשאות מבוססות JWT, ומיגרציות עם Alembic.

## טכנולוגיות

- Python, FastAPI, Uvicorn
- PostgreSQL (חיבור עם `psycopg2`)
- Alembic (מיגרציות)
- JWT (`python-jose`) וגיבוב סיסמאות (`bcrypt`)

## דרישות מקדימות

- Python 3.12 ומעלה
- PostgreSQL מותקן ורץ (פורט 5432 כברירת מחדל)
- מסד נתונים ריק בשם `task_manager`

## מבנה הריפוזיטורי

- `server/` — צד השרת (FastAPI)

## התקנה והרצה של השרת

כל הפקודות מורצות בתיקייה `server` (PowerShell ב-Windows):

```
cd server
```

**1. יצירת סביבה וירטואלית והתקנת החבילות**

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

**2. יצירת קובץ `.env`** באותה תיקייה (הקובץ לא עולה לגיט):

```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=task_manager
DB_USER=postgres
DB_PASSWORD=הסיסמה_של_PostgreSQL
SECRET_KEY=מחרוזת_אקראית_ארוכה
```

ליצירת `SECRET_KEY`:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

**3. יצירת המסד** (פעם אחת): ב-pgAdmin או ב-`psql`, ליצור מסד ריק בשם `task_manager`.

**4. הרצת המיגרציות** (בונה את כל הטבלאות):

```
alembic upgrade head
```

**5. הרצת השרת:**

```
uvicorn main:app --reload
```

השרת רץ על `http://127.0.0.1:8000`, ותיעוד אינטראקטיבי (Swagger) זמין ב-`http://127.0.0.1:8000/docs`.

## תפקידים והרשאות

| תפקיד | הרשאות |
|---|---|
| `admin` (מנהל) | גישה לכל דבר: קריאה, יצירה, עדכון ומחיקה של כל הנתונים |
| `secretary` (מזכיר) | רואה את כל הנתונים, **לקריאה בלבד**. כל פעולת כתיבה מחזירה 403 |
| `user` (משתמש) | ניגש רק לנתונים שלו (המשימות שלו והתגובות על המשימות שלו) |

- **הרשמה** (`/register`) יוצרת תמיד משתמש בתפקיד `user`. אי אפשר לבחור תפקיד בהרשמה.
- **יצירת מנהל או מזכיר:** נרשמים כרגיל, ואז משנים את התפקיד במסד (ב-pgAdmin: Query Tool על `task_manager`):

```sql
UPDATE users SET role = 'admin' WHERE email = 'המייל_שלך';
UPDATE users SET role = 'secretary' WHERE email = 'מייל_של_המזכיר';
```

התפקיד נקרא מהמסד בכל בקשה. אחרי השינוי כדאי להתחבר מחדש כדי לקבל טוקן עדכני.

## איך ניגשים לקריאות

### דרך Swagger (הכי נוח)

1. לפתוח `http://127.0.0.1:8000/docs`.
2. ב-`POST /register` ליצור משתמש (שם, מייל, סיסמה של 8 תווים לפחות).
3. ללחוץ על **Authorize** (למעלה), להזין את **המייל** בשדה `username` ואת הסיסמה, ולאשר.
4. מעכשיו כל קריאה נשלחת עם הטוקן. כדי להתנתק: **Authorize ← Logout**.

### דרך שורת פקודה (curl)

ב-PowerShell יש להשתמש ב-`curl.exe` (כי `curl` הוא כינוי לפקודה אחרת).

התחברות וקבלת טוקן:

```
curl.exe -X POST http://127.0.0.1:8000/login -d "username=המייל&password=הסיסמה"
```

התשובה מכילה `access_token` ו-`refresh_token`. את ה-`access_token` שולחים בכותרת `Authorization` בכל קריאה:

```
curl.exe http://127.0.0.1:8000/tasks -H "Authorization: Bearer <הטוקן>"
```

יצירת משימה:

```
curl.exe -X POST http://127.0.0.1:8000/tasks -H "Authorization: Bearer <הטוקן>" -H "Content-Type: application/json" -d "{\"title\": \"משימה ראשונה\"}"
```

ה-`access_token` תקף 15 דקות. ה-`refresh_token` תקף 7 ימים, ומשמש רק לקבלת זוג טוקנים חדש בלי להתחבר שוב:

```
curl.exe -X POST http://127.0.0.1:8000/refresh -H "Content-Type: application/json" -d "{\"refresh_token\": \"<ה-refresh_token>\"}"
```

## רשימת הקריאות

כל הקריאות, מלבד `/register`, `/login` ו-`/refresh`, דורשות טוקן.

| שיטה | כתובת | מנהל | מזכיר | משתמש |
|---|---|---|---|---|
| POST | `/register` | פתוח לכולם | | |
| POST | `/login` | פתוח לכולם | | |
| POST | `/refresh` | פתוח (עם refresh token בגוף הבקשה) | | |
| GET | `/me` | כן | כן | כן (מחזיר את המשתמש המחובר) |
| GET | `/users` | כן | כן | 403 |
| GET | `/users/{id}` | כל משתמש | כל משתמש | רק את עצמו |
| DELETE | `/users/{id}` | כן | 403 | 403 |
| POST | `/projects` | כן | 403 | 403 |
| GET | `/projects`, `/projects/{id}` | כן | כן | כן |
| POST | `/tasks` | כן (אפשר לשייך לכל משתמש) | 403 | כן (משויך אליו) |
| GET | `/tasks`, `/tasks/{id}` | הכול | הכול | רק שלו |
| PUT | `/tasks/{id}` | הכול | 403 | רק שלו |
| DELETE | `/tasks/{id}` | הכול | 403 | רק שלו |
| POST | `/tasks/{id}/comments` | כל משימה | 403 | רק על משימה שלו |
| GET | `/tasks/{id}/comments` | כל משימה | כל משימה | רק על משימה שלו |
| DELETE | `/comments/{id}` | הכול | 403 | רק התגובות שכתב |

## קודי תשובה

| קוד | משמעות |
|---|---|
| 200 / 201 | הצלחה |
| 401 | אין טוקן, או שהטוקן שגוי או שפג תוקפו |
| 403 | המשתמש מזוהה, אבל אין לו הרשאה לפעולה |
| 404 | הפריט לא נמצא |
| 409 | כתובת המייל כבר רשומה |
| 422 | בקשה לא תקינה (למשל סיסמה קצרה מדי או JSON שגוי) |

## מיגרציות

המיגרציות נמצאות בתיקייה `alembic/versions`:

1. `initial_schema`: טבלאות `users`, `projects`, `tasks`.
2. `auth_comments_roles`: סיסמאות, תפקידים, שדות נוספים למשימות וטבלת `comments`.

פקודות שימושיות:

```
alembic upgrade head      # הרצת כל המיגרציות
alembic current           # הגרסה הנוכחית במסד
alembic downgrade -1      # ביטול המיגרציה האחרונה
```