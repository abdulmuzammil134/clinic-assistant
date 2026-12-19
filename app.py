import csv
import io
import os
import re
import sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, Response, g, jsonify, redirect, render_template, request, url_for

from assistant import Assistant

BASE = Path(__file__).parent


def load_env(path=BASE / ".env"):
    """Read KEY=value lines from .env without overriding variables already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.strip().startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip())


def create_app(db_path=None, assistant=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.environ.get("DB_PATH", str(BASE / "leads.db"))
    app.config["ADMIN_PASSWORD"] = os.environ.get("ADMIN_PASSWORD", "change-me")
    bot = assistant or Assistant()

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB_PATH"])
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(_):
        conn = g.pop("db", None)
        if conn:
            conn.close()

    with app.app_context():
        db().executescript("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                preferred_time TEXT,
                question TEXT,
                status TEXT NOT NULL DEFAULT 'new'
            );
        """)

    def admin_only(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            auth = request.authorization
            if not auth or auth.password != app.config["ADMIN_PASSWORD"]:
                return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="admin"'})
            return view(*args, **kwargs)
        return wrapper

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.post("/api/chat")
    def chat():
        message = (request.get_json(silent=True) or {}).get("message", "")
        if not message.strip():
            return jsonify(error="Type a question first."), 400
        return jsonify(bot.reply(message))

    @app.post("/api/lead")
    def lead():
        data = request.get_json(silent=True) or {}
        name = data.get("name", "").strip()[:80]
        phone = re.sub(r"[^\d+]", "", data.get("phone", ""))
        if not name or not re.fullmatch(r"\+?\d{10,13}", phone):
            return jsonify(error="Please enter your name and a 10-digit phone number."), 400
        db().execute(
            "INSERT INTO leads (created_at, name, phone, preferred_time, question) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), name, phone,
             data.get("preferred_time", "").strip()[:80], data.get("question", "").strip()[:500]),
        )
        db().commit()
        return jsonify(ok=True, message=f"Thanks {name.split()[0]}, the front desk will call you to confirm.")

    @app.get("/admin")
    @admin_only
    def admin():
        rows = db().execute("SELECT * FROM leads ORDER BY id DESC").fetchall()
        return render_template("admin.html", leads=rows)

    @app.post("/admin/leads/<int:lead_id>/status")
    @admin_only
    def set_status(lead_id):
        status = request.form.get("status", "")
        if status in ("new", "called", "booked", "no answer"):
            db().execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))
            db().commit()
        return redirect(url_for("admin"))

    @app.get("/admin/leads.csv")
    @admin_only
    def export():
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["id", "created_at", "name", "phone", "preferred_time", "question", "status"])
        for row in db().execute("SELECT * FROM leads ORDER BY id"):
            writer.writerow(list(row))
        return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=leads.csv"})

    return app


if __name__ == "__main__":
    load_env()
    create_app().run(debug=True, port=int(os.environ.get("PORT", 5000)))
