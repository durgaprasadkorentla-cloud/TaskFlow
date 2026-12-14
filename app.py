
import os
import re
import json
import sqlite3
import hashlib
import secrets
import smtplib
import ssl
import threading
import time

from email.message import EmailMessage
from datetime import datetime, timedelta, timezone, date
from contextlib import closing
from functools import wraps
from zoneinfo import ZoneInfo

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    jsonify,
)

from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv


# --------------------------------------------------
# ENVIRONMENT AND APP CONFIGURATION
# --------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

load_dotenv(os.path.join(BASE_DIR, ".env"))

app = Flask(__name__)

# Keep development convenient, but never let production use a known fallback.
APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
SECRET_KEY = os.environ.get("SECRET_KEY")

if not SECRET_KEY:
    if APP_ENV == "production":
        raise RuntimeError(
            "SECRET_KEY is required when APP_ENV is set to 'production'."
        )

    SECRET_KEY = secrets.token_urlsafe(32)

app.config["SECRET_KEY"] = SECRET_KEY

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("COOKIE_SECURE", "0") == "1"
)

DATABASE = os.path.join(BASE_DIR, "taskflow.db")

MAIL_SERVER = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
MAIL_PORT = int(os.environ.get("MAIL_PORT", "465"))
MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
MAIL_DEFAULT_SENDER = os.environ.get(
    "MAIL_DEFAULT_SENDER",
    MAIL_USERNAME
)

APP_BASE_URL = os.environ.get(
    "APP_BASE_URL",
    "http://127.0.0.1:5000"
)

RESET_TOKEN_MINUTES = 30

# Daily reminder configuration
REMINDER_HOUR = 9
REMINDER_MINUTE = 0
REMINDER_TIMEZONE = ZoneInfo("Asia/Kolkata")

# Check the scheduler once every 30 seconds.
SCHEDULER_CHECK_SECONDS = 30


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_db_connection():
    conn = sqlite3.connect(DATABASE, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_table():
    """Create tables and safely add missing columns."""

    with closing(get_db_connection()) as conn:
        with conn:

            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    expires_at TEXT NOT NULL,
                    used_at TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    status TEXT DEFAULT 'Pending'
                )
            """)

            columns = conn.execute(
                "PRAGMA table_info(tasks)"
            ).fetchall()

            column_names = {
                column["name"] for column in columns
            }

            if "priority" not in column_names:
                conn.execute("""
                    ALTER TABLE tasks
                    ADD COLUMN priority TEXT DEFAULT 'Medium'
                """)

            if "due_date" not in column_names:
                conn.execute("""
                    ALTER TABLE tasks
                    ADD COLUMN due_date DATE
                """)

            if "user_id" not in column_names:
                conn.execute("""
                    ALTER TABLE tasks
                    ADD COLUMN user_id INTEGER REFERENCES users(id)
                """)

            # Preserve existing unassigned tasks.
            conn.execute("""
                UPDATE tasks
                SET user_id = (
                    SELECT id FROM users ORDER BY id LIMIT 1
                )
                WHERE user_id IS NULL
                AND EXISTS (
                    SELECT 1 FROM users
                )
            """)

            # Daily email reminder tracking.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS reminder_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    reminder_date TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'sending',
                    sent_at TEXT,
                    UNIQUE(user_id, reminder_date),
                    FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_tasks_user_due
                ON tasks(user_id, status, due_date)
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_reset_token_hash
                ON password_reset_tokens(token_hash)
            """)


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------

def valid_due_date(value):
    if not value:
        return None

    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return None


def valid_email(value):
    return bool(
        re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            value or ""
        )
    )


def valid_priority(value):
    if value in ["High", "Medium", "Low"]:
        return value

    return "Medium"


def valid_status(value):
    if value in ["Pending", "Completed"]:
        return value

    return None


# --------------------------------------------------
# LOGIN PROTECTION
# --------------------------------------------------

def login_required(view_function):

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        return view_function(*args, **kwargs)

    return wrapped_view


def api_login_required(view_function):

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):

        if "user_id" not in session:
            return jsonify({
                "success": False,
                "message": "Please log in first."
            }), 401

        return view_function(*args, **kwargs)

    return wrapped_view


# --------------------------------------------------
# EMAIL HELPER
# --------------------------------------------------

def send_email(recipient, subject, body):

    if not MAIL_USERNAME or not MAIL_PASSWORD:
        raise RuntimeError(
            "Gmail SMTP credentials are missing from .env."
        )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = MAIL_DEFAULT_SENDER
    message["To"] = recipient
    message.set_content(body)

    context = ssl.create_default_context()

    if MAIL_PORT == 465:

        with smtplib.SMTP_SSL(
            MAIL_SERVER,
            MAIL_PORT,
            context=context,
            timeout=30
        ) as server:

            server.login(MAIL_USERNAME, MAIL_PASSWORD)
            server.send_message(message)

    else:

        with smtplib.SMTP(
            MAIL_SERVER,
            MAIL_PORT,
            timeout=30
        ) as server:

            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(MAIL_USERNAME, MAIL_PASSWORD)
            server.send_message(message)


# --------------------------------------------------
# PASSWORD RESET HELPERS
# --------------------------------------------------

def create_password_reset_token(user_id):

    token = secrets.token_urlsafe(32)

    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=RESET_TOKEN_MINUTES)
    ).isoformat()

    with closing(get_db_connection()) as conn:
        with conn:

            conn.execute("""
                UPDATE password_reset_tokens
                SET used_at = ?
                WHERE user_id = ?
                AND used_at IS NULL
            """, (
                datetime.now(timezone.utc).isoformat(),
                user_id
            ))

            conn.execute("""
                INSERT INTO password_reset_tokens
                (user_id, token_hash, expires_at)
                VALUES (?, ?, ?)
            """, (
                user_id,
                token_hash,
                expires_at
            ))

    return token


def send_password_reset_email(email, token):

    reset_link = (
        f"{APP_BASE_URL.rstrip('/')}"
        f"{url_for('reset_password', token=token)}"
    )

    body = f"""
Hello,

We received a request to reset your TaskFlow account password.

Use the link below to create a new password:

{reset_link}

This link expires in {RESET_TOKEN_MINUTES} minutes.

If you did not request a password reset, you can ignore this email.

Thank you,
TaskFlow Team
"""

    send_email(
        email,
        "TaskFlow - Password Reset",
        body
    )


# --------------------------------------------------
# DAILY EMAIL REMINDER SYSTEM
# --------------------------------------------------

def send_daily_reminder_email(user, tasks, today):

    task_lines = []

    for task in tasks:

        due = task["due_date"]

        if due < today:
            label = "OVERDUE"
        else:
            label = "DUE TODAY"

        task_lines.append(
            f"- {task['title']} [{label}] - Due: {due}"
        )

    task_text = "\n".join(task_lines)

    body = f"""
Hello {user['name']},

Here is your daily TaskFlow reminder.

Date: {today}

You have {len(tasks)} pending task(s) that are due today or overdue.

{task_text}

Open TaskFlow and update your tasks when you complete them.

Have a productive day!

TaskFlow Team
"""

    send_email(
        user["email"],
        "TaskFlow - Your Daily Task Reminder",
        body
    )


def process_daily_reminders():

    now = datetime.now(REMINDER_TIMEZONE)

    today = now.date().isoformat()

    # Do not send before 9:00 AM India time.
    if (now.hour, now.minute) < (
        REMINDER_HOUR,
        REMINDER_MINUTE
    ):
        return

    with closing(get_db_connection()) as conn:

        users = conn.execute("""
            SELECT DISTINCT u.id, u.name, u.email
            FROM users u
            INNER JOIN tasks t ON t.user_id = u.id
            WHERE t.status = 'Pending'
            AND t.due_date IS NOT NULL
            AND t.due_date <= ?
        """, (today,)).fetchall()

    for user in users:

        tasks = None

        # Reserve today's reminder before sending.
        # The UNIQUE constraint prevents duplicate daily emails.
        try:

            with closing(get_db_connection()) as conn:

                with conn:

                    cursor = conn.execute("""
                        INSERT OR IGNORE INTO reminder_logs
                        (user_id, reminder_date, status)
                        VALUES (?, ?, 'sending')
                    """, (
                        user["id"],
                        today
                    ))

                    if cursor.rowcount != 1:
                        continue

            with closing(get_db_connection()) as conn:

                tasks = conn.execute("""
                    SELECT id, title, due_date
                    FROM tasks
                    WHERE user_id = ?
                    AND status = 'Pending'
                    AND due_date IS NOT NULL
                    AND due_date <= ?
                    ORDER BY due_date ASC
                """, (
                    user["id"],
                    today
                )).fetchall()

            if not tasks:
                with closing(get_db_connection()) as conn:
                    with conn:
                        conn.execute("""
                            DELETE FROM reminder_logs
                            WHERE user_id = ?
                            AND reminder_date = ?
                            AND status = 'sending'
                        """, (
                            user["id"],
                            today
                        ))
                continue

            send_daily_reminder_email(
                user,
                tasks,
                today
            )

            with closing(get_db_connection()) as conn:
                with conn:
                    conn.execute("""
                        UPDATE reminder_logs
                        SET status = 'sent',
                            sent_at = ?
                        WHERE user_id = ?
                        AND reminder_date = ?
                    """, (
                        datetime.now(timezone.utc).isoformat(),
                        user["id"],
                        today
                    ))

            app.logger.info(
                "Daily reminder sent to user ID %s",
                user["id"]
            )

        except Exception:

            app.logger.exception(
                "Daily reminder failed for user ID %s",
                user["id"]
            )

            # Remove failed reservation so a later scheduler
            # check can retry the email.
            with closing(get_db_connection()) as conn:
                with conn:
                    conn.execute("""
                        DELETE FROM reminder_logs
                        WHERE user_id = ?
                        AND reminder_date = ?
                        AND status = 'sending'
                    """, (
                        user["id"],
                        today
                    ))


def reminder_scheduler():

    app.logger.info(
        "TaskFlow daily reminder scheduler started. "
        "Scheduled time: 09:00 Asia/Kolkata"
    )

    while True:

        try:
            process_daily_reminders()

        except Exception:
            app.logger.exception(
                "Daily reminder scheduler error."
            )

        time.sleep(SCHEDULER_CHECK_SECONDS)


def start_reminder_scheduler():

    scheduler_thread = threading.Thread(
        target=reminder_scheduler,
        name="TaskFlowReminderScheduler",
        daemon=True
    )

    scheduler_thread.start()


# --------------------------------------------------
# HOME / DASHBOARD
# --------------------------------------------------

@app.route("/")
@login_required
def home():

    user_id = session["user_id"]

    search_query = request.args.get(
        "search", ""
    ).strip()

    priority_filter = request.args.get(
        "priority", "All"
    )

    status_filter = request.args.get(
        "status", "All"
    )

    sort_by = request.args.get(
        "sort", "newest"
    )

    sql = "SELECT * FROM tasks WHERE user_id = ?"

    conditions = []
    values = [user_id]

    if search_query:
        conditions.append("title LIKE ?")
        values.append(f"%{search_query}%")

    if priority_filter in ["High", "Medium", "Low"]:
        conditions.append("priority = ?")
        values.append(priority_filter)

    if status_filter in ["Pending", "Completed"]:
        conditions.append("status = ?")
        values.append(status_filter)

    if conditions:
        sql += " AND " + " AND ".join(conditions)

    sort_options = {
        "newest": "id DESC",
        "oldest": "id ASC",
        "due_soon": "(due_date IS NULL) ASC, due_date ASC",
        "due_later": "(due_date IS NULL) ASC, due_date DESC"
    }

    sql += " ORDER BY " + sort_options.get(
        sort_by,
        "id DESC"
    )

    with closing(get_db_connection()) as conn:

        tasks = conn.execute(
            sql,
            values
        ).fetchall()

        stats = conn.execute("""
            SELECT
                COUNT(*) AS total,

                COALESCE(SUM(
                    CASE WHEN status = 'Pending'
                    THEN 1 ELSE 0 END
                ), 0) AS pending,

                COALESCE(SUM(
                    CASE WHEN status = 'Completed'
                    THEN 1 ELSE 0 END
                ), 0) AS completed,

                COALESCE(SUM(
                    CASE WHEN priority = 'High'
                    THEN 1 ELSE 0 END
                ), 0) AS high_priority

            FROM tasks
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    return render_template(
        "index.html",
        tasks=tasks,
        search_query=search_query,
        priority_filter=priority_filter,
        status_filter=status_filter,
        sort_by=sort_by,
        stats=stats
    )


# --------------------------------------------------
# ADD TASK
# --------------------------------------------------

@app.route("/add_task", methods=["POST"])
@login_required
def add_task():

    title = request.form.get(
        "title", ""
    ).strip()

    description = request.form.get(
        "description", ""
    ).strip()

    priority = valid_priority(
        request.form.get("priority", "Medium")
    )

    due_date = valid_due_date(
        request.form.get("due_date", "").strip()
    )

    if title:

        with closing(get_db_connection()) as conn:
            with conn:

                conn.execute("""
                    INSERT INTO tasks
                    (title, description, priority, due_date, user_id)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    title,
                    description,
                    priority,
                    due_date,
                    session["user_id"]
                ))

    return redirect(url_for("home"))


# --------------------------------------------------
# COMPLETE TASK
# --------------------------------------------------

@app.route("/complete_task/<int:task_id>", methods=["POST"])
@login_required
def complete_task(task_id):

    with closing(get_db_connection()) as conn:
        with conn:

            conn.execute("""
                UPDATE tasks
                SET status = 'Completed'
                WHERE id = ? AND user_id = ?
            """, (
                task_id,
                session["user_id"]
            ))

    return redirect(url_for("home"))


# --------------------------------------------------
# DELETE TASK
# --------------------------------------------------

@app.route("/delete_task/<int:task_id>", methods=["POST"])
@login_required
def delete_task(task_id):

    with closing(get_db_connection()) as conn:
        with conn:

            conn.execute("""
                DELETE FROM tasks
                WHERE id = ? AND user_id = ?
            """, (
                task_id,
                session["user_id"]
            ))

    return redirect(url_for("home"))


# --------------------------------------------------
# EDIT TASK
# --------------------------------------------------

@app.route("/edit_task/<int:task_id>", methods=["GET", "POST"])
@login_required
def edit_task(task_id):

    user_id = session["user_id"]

    with closing(get_db_connection()) as conn:

        task = conn.execute("""
            SELECT *
            FROM tasks
            WHERE id = ? AND user_id = ?
        """, (
            task_id,
            user_id
        )).fetchone()

        if task is None:
            return "Task not found", 404

        if request.method == "POST":

            title = request.form.get(
                "title", ""
            ).strip()

            description = request.form.get(
                "description", ""
            ).strip()

            priority = valid_priority(
                request.form.get("priority", "Medium")
            )

            due_date = valid_due_date(
                request.form.get("due_date", "").strip()
            )

            if title:

                with conn:
                    conn.execute("""
                        UPDATE tasks
                        SET title = ?,
                            description = ?,
                            priority = ?,
                            due_date = ?
                        WHERE id = ? AND user_id = ?
                    """, (
                        title,
                        description,
                        priority,
                        due_date,
                        task_id,
                        user_id
                    ))

                return redirect(url_for("home"))

    return render_template(
        "edit_task.html",
        task=task
    )


# --------------------------------------------------
# USER LOGIN
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():

    error = None

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        if not email or not password:

            error = "Please enter your email and password."

        else:

            with closing(get_db_connection()) as conn:

                user = conn.execute("""
                    SELECT *
                    FROM users
                    WHERE email = ?
                """, (email,)).fetchone()

            if user and check_password_hash(
                user["password_hash"],
                password
            ):

                session.clear()

                session["user_id"] = user["id"]
                session["user_name"] = user["name"]

                return redirect(url_for("home"))

            error = "Invalid email or password."

    return render_template(
        "login.html",
        error=error
    )


# --------------------------------------------------
# USER LOGOUT
# --------------------------------------------------

@app.route("/logout", methods=["POST"])
def logout():

    session.clear()

    return redirect(url_for("login"))


# --------------------------------------------------
# USER REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    error = None
    success = None

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not name or not email or not password or not confirm_password:
            error = "Please fill in all fields."

        elif not valid_email(email):
            error = "Please enter a valid email address."

        elif password != confirm_password:
            error = "Passwords do not match."

        elif len(password) < 8:
            error = "Password must contain at least 8 characters."

        else:

            password_hash = generate_password_hash(password)

            with closing(get_db_connection()) as conn:

                try:

                    with conn:

                        cursor = conn.execute("""
                            INSERT INTO users
                            (name, email, password_hash)
                            VALUES (?, ?, ?)
                        """, (
                            name,
                            email,
                            password_hash
                        ))

                        new_user_id = cursor.lastrowid

                        # Preserve any old unassigned tasks.
                        conn.execute("""
                            UPDATE tasks
                            SET user_id = ?
                            WHERE user_id IS NULL
                        """, (new_user_id,))

                    success = (
                        "Your account has been created successfully!"
                    )

                except sqlite3.IntegrityError:

                    error = (
                        "This email address is already registered."
                    )

    return render_template(
        "register.html",
        error=error,
        success=success
    )


# --------------------------------------------------
# FORGOT PASSWORD
# --------------------------------------------------

@app.route("/forgot_password", methods=["GET", "POST"])
def forgot_password():

    error = None
    success = None

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        if not email:

            error = "Please enter your registered email address."

        else:

            try:

                with closing(get_db_connection()) as conn:

                    user = conn.execute("""
                        SELECT id, email
                        FROM users
                        WHERE email = ?
                    """, (email,)).fetchone()

                if user:

                    token = create_password_reset_token(
                        user["id"]
                    )

                    send_password_reset_email(
                        user["email"],
                        token
                    )

                # Do not reveal whether an account exists.
                success = (
                    "If an account exists with that email, "
                    "a password reset link has been sent. "
                    "Please check your inbox."
                )

            except Exception:

                app.logger.exception(
                    "Password reset email could not be sent."
                )

                error = (
                    "We couldn't send the reset email right now. "
                    "Please try again later."
                )

    return render_template(
        "forgot_password.html",
        error=error,
        success=success
    )


# --------------------------------------------------
# RESET PASSWORD
# --------------------------------------------------

@app.route("/reset_password/<token>", methods=["GET", "POST"])
def reset_password(token):

    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    now = datetime.now(timezone.utc).isoformat()

    with closing(get_db_connection()) as conn:

        reset_record = conn.execute("""
            SELECT *
            FROM password_reset_tokens
            WHERE token_hash = ?
            AND used_at IS NULL
        """, (token_hash,)).fetchone()

    if reset_record is None:

        return (
            "This password reset link is invalid or has already been used.",
            400
        )

    try:

        expiry_time = datetime.fromisoformat(
            reset_record["expires_at"]
        )

        if expiry_time <= datetime.now(timezone.utc):

            return (
                "This password reset link has expired. "
                "Please request a new one.",
                400
            )

    except ValueError:

        return "Invalid password reset link.", 400

    error = None

    if request.method == "POST":

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not password or not confirm_password:

            error = "Please fill in both password fields."

        elif len(password) < 8:

            error = "Password must contain at least 8 characters."

        elif password != confirm_password:

            error = "Passwords do not match."

        else:

            new_password_hash = generate_password_hash(password)

            with closing(get_db_connection()) as conn:

                with conn:

                    cursor = conn.execute("""
                        UPDATE password_reset_tokens
                        SET used_at = ?
                        WHERE id = ?
                        AND used_at IS NULL
                        AND expires_at > ?
                    """, (
                        now,
                        reset_record["id"],
                        now
                    ))

                    if cursor.rowcount != 1:

                        return (
                            "This reset link is invalid or expired. "
                            "Please request a new one.",
                            400
                        )

                    conn.execute("""
                        UPDATE users
                        SET password_hash = ?
                        WHERE id = ?
                    """, (
                        new_password_hash,
                        reset_record["user_id"]
                    ))

                    conn.execute("""
                        UPDATE password_reset_tokens
                        SET used_at = ?
                        WHERE user_id = ?
                        AND used_at IS NULL
                    """, (
                        now,
                        reset_record["user_id"]
                    ))

            return render_template(
                "login.html",
                error=None,
                success=(
                    "Your password has been reset successfully. "
                    "Please log in."
                )
            )

    return render_template(
        "reset_password.html",
        error=error,
        token=token
    )


# --------------------------------------------------
# REST API - LIST AND CREATE TASKS
# --------------------------------------------------

@app.route("/api/tasks", methods=["GET", "POST"])
@api_login_required
def api_tasks():

    user_id = session["user_id"]

    if request.method == "GET":

        with closing(get_db_connection()) as conn:

            tasks = conn.execute("""
                SELECT *
                FROM tasks
                WHERE user_id = ?
                ORDER BY id DESC
            """, (user_id,)).fetchall()

        return jsonify({
            "success": True,
            "count": len(tasks),
            "tasks": [dict(task) for task in tasks]
        })

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON object is required."
        }), 400

    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()
    priority = valid_priority(data.get("priority", "Medium"))
    due_date = valid_due_date(data.get("due_date"))

    if not title:
        return jsonify({
            "success": False,
            "message": "Task title is required."
        }), 400

    with closing(get_db_connection()) as conn:

        with conn:

            cursor = conn.execute("""
                INSERT INTO tasks
                (title, description, priority, due_date, user_id)
                VALUES (?, ?, ?, ?, ?)
            """, (
                title,
                description,
                priority,
                due_date,
                user_id
            ))

            task_id = cursor.lastrowid

    return jsonify({
        "success": True,
        "message": "Task created successfully.",
        "task_id": task_id
    }), 201


# --------------------------------------------------
# REST API - GET, UPDATE AND DELETE ONE TASK
# --------------------------------------------------


@app.route("/api/tasks/<int:task_id>", methods=["GET", "PUT", "PATCH", "DELETE"])
@api_login_required
def api_task_detail(task_id):

    user_id = session["user_id"]

    with closing(get_db_connection()) as conn:
        task = conn.execute("""
            SELECT *
            FROM tasks
            WHERE id = ? AND user_id = ?
        """, (task_id, user_id)).fetchone()

    if task is None:
        return jsonify({
            "success": False,
            "message": "Task not found."
        }), 404

    if request.method == "GET":
        return jsonify({
            "success": True,
            "task": dict(task)
        })

    if request.method == "DELETE":
        with closing(get_db_connection()) as conn:
            with conn:
                conn.execute("""
                    DELETE FROM tasks
                    WHERE id = ? AND user_id = ?
                """, (task_id, user_id))

        return jsonify({
            "success": True,
            "message": "Task deleted successfully."
        })

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON object is required."
        }), 400

    if request.method == "PATCH" and not data:
        return jsonify({
            "success": False,
            "message": "Provide at least one field to update."
        }), 400

    # PUT replaces the task; PATCH preserves unspecified fields.
    if request.method == "PUT":
        title = str(data.get("title", "") or "").strip()
        description = str(data.get("description", "") or "").strip()
        priority = valid_priority(data.get("priority", "Medium"))
        due_date = valid_due_date(data.get("due_date"))
        status = valid_status(data.get("status", "Pending"))

    else:
        title = str(data.get("title", task["title"]) or "").strip()

        description = str(
            data.get("description", task["description"]) or ""
        ).strip()

        priority = valid_priority(
            data.get("priority", task["priority"] or "Medium")
        )

        due_date = valid_due_date(
            data.get("due_date", task["due_date"])
        )

        status = valid_status(
            data.get("status", task["status"])
        )

    if not title:
        return jsonify({
            "success": False,
            "message": "Task title cannot be empty."
        }), 400

    if status is None:
        return jsonify({
            "success": False,
            "message": "Status must be Pending or Completed."
        }), 400

    with closing(get_db_connection()) as conn:
        with conn:
            conn.execute("""
                UPDATE tasks
                SET title = ?,
                    description = ?,
                    priority = ?,
                    due_date = ?,
                    status = ?
                WHERE id = ? AND user_id = ?
            """, (
                title,
                description,
                priority,
                due_date,
                status,
                task_id,
                user_id
            ))

    return jsonify({
        "success": True,
        "message": "Task updated successfully."
    })


# --------------------------------------------------
# API - TASKS FOR BROWSER NOTIFICATIONS
# --------------------------------------------------

@app.route("/api/reminders/today", methods=["GET"])
@api_login_required
def api_today_reminders():

    today = datetime.now(
        REMINDER_TIMEZONE
    ).date().isoformat()

    with closing(get_db_connection()) as conn:

        tasks = conn.execute("""
            SELECT id, title, due_date, priority
            FROM tasks
            WHERE user_id = ?
            AND status = 'Pending'
            AND due_date IS NOT NULL
            AND due_date <= ?
            ORDER BY due_date ASC
        """, (
            session["user_id"],
            today
        )).fetchall()

    return jsonify({
        "success": True,
        "date": today,
        "count": len(tasks),
        "tasks": [dict(task) for task in tasks]
    })


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.route("/health", methods=["GET"])
def health():

    return jsonify({
        "success": True,
        "application": "TaskFlow",
        "status": "running"
    })

@app.route("/calendar")
def calendar():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    with closing(get_db_connection()) as conn:
        rows = conn.execute("""
            SELECT id, title, description, priority, status, due_date
            FROM tasks
            WHERE user_id = ?
              AND due_date IS NOT NULL
              AND TRIM(due_date) != ''
            ORDER BY due_date ASC, id DESC
        """, (session["user_id"],)).fetchall()

    calendar_tasks = [dict(row) for row in rows]

    return render_template(
        "calendar.html",
        calendar_tasks=calendar_tasks
    )


# --------------------------------------------------
# START APPLICATION
# --------------------------------------------------

if __name__ == "__main__":

    create_table()

    debug_mode = (
        os.environ.get("FLASK_DEBUG", "0") == "1"
    )

    # Avoid starting two scheduler threads when Flask's
    # development reloader is enabled.
    if (
        not debug_mode
        or os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    ):
        start_reminder_scheduler()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=debug_mode,
        use_reloader=debug_mode
    )
