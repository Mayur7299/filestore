import os
import uuid
import boto3
import psycopg2
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, render_template, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-me-in-production")

# --- Config ---
S3_BUCKET      = os.environ["S3_BUCKET"]
AWS_REGION     = os.environ.get("AWS_REGION", "us-east-1")
DB_HOST        = os.environ["DB_HOST"]
DB_PORT        = os.environ.get("DB_PORT", "5432")
DB_NAME        = os.environ["DB_NAME"]
DB_USER        = os.environ["DB_USER"]
DB_PASSWORD    = os.environ["DB_PASSWORD"]
MAX_UPLOAD_MB  = int(os.environ.get("MAX_UPLOAD_MB", "100"))
ALLOWED_TYPES  = {
    "image/jpeg", "image/png", "image/gif", "image/webp",
    "application/pdf", "text/plain", "text/csv",
    "application/zip", "application/json",
    "video/mp4", "audio/mpeg",
}

# --- S3 Client ---
s3 = boto3.client("s3", region_name=AWS_REGION)


# --- DB helpers ---
def get_db():
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT, dbname=DB_NAME,
        user=DB_USER, password=DB_PASSWORD,
        connect_timeout=5,
    )


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id          SERIAL PRIMARY KEY,
            username    TEXT UNIQUE NOT NULL,
            email       TEXT UNIQUE NOT NULL,
            password    TEXT NOT NULL,
            created_at  TIMESTAMPTZ DEFAULT NOW()
        );
        CREATE TABLE IF NOT EXISTS files (
            id            SERIAL PRIMARY KEY,
            user_id       INTEGER REFERENCES users(id) ON DELETE CASCADE,
            filename      TEXT NOT NULL,
            s3_key        TEXT UNIQUE NOT NULL,
            size_bytes    BIGINT,
            content_type  TEXT,
            uploaded_at   TIMESTAMPTZ DEFAULT NOW()
        );
    """)
    conn.commit()
    cur.close()
    conn.close()


# --- Auth decorator ---
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# ================================================================
#  Auth routes
# ================================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        email    = request.form["email"].strip()
        password = request.form["password"]

        if not username or not email or not password:
            flash("All fields are required.", "error")
            return render_template("register.html")

        try:
            conn = get_db()
            cur  = conn.cursor()
            cur.execute(
                "INSERT INTO users (username, email, password) VALUES (%s, %s, %s) RETURNING id",
                (username, email, generate_password_hash(password)),
            )
            user_id = cur.fetchone()[0]
            conn.commit()
            cur.close()
            conn.close()
            session["user_id"]  = user_id
            session["username"] = username
            return redirect(url_for("dashboard"))
        except psycopg2.errors.UniqueViolation:
            flash("Username or email already exists.", "error")
            return render_template("register.html")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        conn = get_db()
        cur  = conn.cursor()
        cur.execute("SELECT id, password FROM users WHERE username = %s", (username,))
        row = cur.fetchone()
        cur.close()
        conn.close()

        if row and check_password_hash(row[1], password):
            session["user_id"]  = row[0]
            session["username"] = username
            return redirect(url_for("dashboard"))

        flash("Invalid credentials.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ================================================================
#  Dashboard & file list
# ================================================================

@app.route("/")
@login_required
def dashboard():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("""
        SELECT id, filename, size_bytes, content_type, uploaded_at
        FROM files WHERE user_id = %s ORDER BY uploaded_at DESC
    """, (session["user_id"],))
    files = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("dashboard.html", files=files, username=session["username"],
                           max_mb=MAX_UPLOAD_MB)


# ================================================================
#  Upload
# ================================================================

@app.route("/upload", methods=["POST"])
@login_required
def upload():
    if "file" not in request.files:
        return jsonify({"error": "No file part"}), 400

    f = request.files["file"]
    if f.filename == "":
        return jsonify({"error": "No selected file"}), 400

    # Size check (before full read)
    f.seek(0, 2)
    size = f.tell()
    f.seek(0)
    if size > MAX_UPLOAD_MB * 1024 * 1024:
        return jsonify({"error": f"File exceeds {MAX_UPLOAD_MB} MB limit"}), 413

    # Type check
    content_type = f.content_type or "application/octet-stream"
    if content_type not in ALLOWED_TYPES:
        return jsonify({"error": f"File type '{content_type}' not allowed"}), 415

    filename  = secure_filename(f.filename)
    s3_key    = f"uploads/{session['user_id']}/{uuid.uuid4().hex}/{filename}"

    try:
        s3.upload_fileobj(
            f, S3_BUCKET, s3_key,
            ExtraArgs={"ContentType": content_type, "ServerSideEncryption": "AES256"},
        )
    except ClientError as e:
        return jsonify({"error": str(e)}), 500

    conn = get_db()
    cur  = conn.cursor()
    cur.execute(
        "INSERT INTO files (user_id, filename, s3_key, size_bytes, content_type) VALUES (%s,%s,%s,%s,%s) RETURNING id",
        (session["user_id"], filename, s3_key, size, content_type),
    )
    file_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()

    return jsonify({"success": True, "file_id": file_id, "filename": filename}), 201


# ================================================================
#  Download (pre-signed URL)
# ================================================================

@app.route("/download/<int:file_id>")
@login_required
def download(file_id):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute(
        "SELECT s3_key, filename FROM files WHERE id = %s AND user_id = %s",
        (file_id, session["user_id"]),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        return jsonify({"error": "File not found"}), 404

    s3_key, filename = row
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": S3_BUCKET, "Key": s3_key,
                "ResponseContentDisposition": f'attachment; filename="{filename}"'},
        ExpiresIn=300,
    )
    return redirect(url)


# ================================================================
#  Delete
# ================================================================

@app.route("/delete/<int:file_id>", methods=["POST"])
@login_required
def delete_file(file_id):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute(
        "SELECT s3_key FROM files WHERE id = %s AND user_id = %s",
        (file_id, session["user_id"]),
    )
    row = cur.fetchone()

    if not row:
        cur.close()
        conn.close()
        return jsonify({"error": "Not found"}), 404

    s3_key = row[0]
    try:
        s3.delete_object(Bucket=S3_BUCKET, Key=s3_key)
    except ClientError as e:
        cur.close()
        conn.close()
        return jsonify({"error": str(e)}), 500

    cur.execute("DELETE FROM files WHERE id = %s", (file_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"success": True})


# ================================================================
#  Health check
# ================================================================

@app.route("/health")
def health():
    try:
        conn = get_db()
        conn.close()
        db_ok = True
    except Exception:
        db_ok = False
    return jsonify({"status": "ok" if db_ok else "degraded", "db": db_ok})


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=False)
