import os
import uuid
import hmac
import hashlib
import secrets
import re

from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.utils import secure_filename
from itsdangerous import (
    URLSafeTimedSerializer,
    BadSignature,
    SignatureExpired
)
import psycopg2
from psycopg2.extras import RealDictCursor

app = Flask(__name__)

FRONTEND = "https://jensksnndjdndkdn-arch.github.io"

CORS(
    app,
    resources={
        r"/*": {
            "origins": [FRONTEND],
            "allow_headers": ["Content-Type", "Authorization"],
            "methods": ["GET", "POST", "DELETE", "OPTIONS"]
        }
    }
)

MAX_FILE_SIZE = 50 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = 51 * 1024 * 1024

UPLOAD_DIR = "/tmp/techz_jatin_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


# DATABASE CONNECTION

def get_db():
    database_url = os.environ.get("DATABASE_URL")

    if not database_url:
        raise RuntimeError("DATABASE_URL is missing")

    return psycopg2.connect(
        database_url,
        sslmode="require",
        connect_timeout=10
    )


# SESSION SECURITY

def get_serializer():
    secret = os.environ.get("UPLOAD_TOKEN")

    if not secret:
        raise RuntimeError("UPLOAD_TOKEN is missing")

    return URLSafeTimedSerializer(
        secret_key=secret,
        salt="techz-jatin-vps-session-v2"
    )


def get_current_user():
    auth = request.headers.get("Authorization", "")

    if not auth.startswith("Bearer "):
        return None

    try:
        data = get_serializer().loads(
            auth[7:],
            max_age=12 * 60 * 60
        )

        return data.get("user_id")

    except (BadSignature, SignatureExpired, RuntimeError):
        return None


def hash_key(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


# HOME

@app.route("/")
def home():
    return jsonify({
        "status": "online",
        "project": "Techz Jatin VPS",
        "message": "Backend is running!"
    })


# DATABASE HEALTH CHECK

@app.route("/health")
def health():
    conn = None

    try:
        conn = get_db()

        with conn.cursor() as cur:
            cur.execute("SELECT 1")

        return jsonify({
            "healthy": True,
            "database": "connected",
            "project": "Techz Jatin VPS"
        })

    except Exception:
        app.logger.exception("Database health check failed")

        return jsonify({
            "healthy": False,
            "database": "disconnected"
        }), 503

    finally:
        if conn:
            conn.close()


# LOGIN

@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    supplied = str(data.get("key", ""))

    if not supplied:
        return jsonify({"error": "API key required"}), 400

    owner_key = os.environ.get("UPLOAD_TOKEN")

    if not owner_key:
        return jsonify({"error": "Server key not configured"}), 500

    conn = None

    try:
        conn = get_db()

        with conn.cursor(cursor_factory=RealDictCursor) as cur:

            # Create the owner account on first login.
            if hmac.compare_digest(supplied, owner_key):
                owner_name = os.environ.get(
                    "OWNER_USERNAME", "owner"
                )

                cur.execute(
                    """
                    INSERT INTO public.app_users
                    (username, api_key_hash)
                    VALUES (%s, %s)
                    ON CONFLICT (username) DO NOTHING
                    """,
                    (owner_name, hash_key(owner_key))
                )

                conn.commit()

            cur.execute(
                """
                SELECT id
                FROM public.app_users
                WHERE api_key_hash = %s
                """,
                (hash_key(supplied),)
            )

            user = cur.fetchone()

            if not user:
                return jsonify({"error": "Invalid API Key"}), 401

            user_id = str(user["id"])

        session = get_serializer().dumps({
            "user_id": user_id
        })

        return jsonify({
            "success": True,
            "session": session,
            "expires_in": 43200
        })

    except Exception:
        if conn:
            conn.rollback()

        app.logger.exception("Login failed")
        return jsonify({"error": "Database operation failed"}), 503

    finally:
        if conn:
            conn.close()


# USER PROFILE

@app.route("/api/me", methods=["GET"])
def my_profile():
    user_id = get_current_user()

    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    conn = None

    try:
        conn = get_db()

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT username, credits, slot_limit
                FROM public.app_users
                WHERE id = %s
                """,
                (user_id,)
            )

            user = cur.fetchone()

        if not user:
            return jsonify({"error": "User not found"}), 404

        return jsonify({
            "username": user["username"],
            "credits": user["credits"],
            "slot_limit": user["slot_limit"]
        })

    except Exception:
        app.logger.exception("Profile request failed")
        return jsonify({"error": "Database error"}), 503

    finally:
        if conn:
            conn.close()


# ADMIN: CREATE USER ACCOUNT

@app.route("/api/admin/users", methods=["POST"])
def create_user():
    admin_token = os.environ.get("ADMIN_TOKEN", "")
    auth = request.headers.get("Authorization", "")

    if not admin_token:
        return jsonify({"error": "Admin is not configured"}), 503

    if not hmac.compare_digest(
        auth,
        "Bearer " + admin_token
    ):
        return jsonify({"error": "Admin unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()

    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        return jsonify({"error": "Invalid username"}), 400

    api_key = secrets.token_urlsafe(32)
    conn = None

    try:
        conn = get_db()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.app_users
                (username, api_key_hash, credits, slot_limit)
                VALUES (%s, %s, 30, 3)
                """,
                (username, hash_key(api_key))
            )

        conn.commit()

        return jsonify({
            "success": True,
            "username": username,
            "api_key": api_key,
            "credits": 30,
            "slot_limit": 3,
            "message": "Save this API key securely. It is shown only once."
        }), 201

    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()

        return jsonify({"error": "Username already exists"}), 409

    except Exception:
        if conn:
            conn.rollback()

        app.logger.exception("User creation failed")
        return jsonify({"error": "Database error"}), 503

    finally:
        if conn:
            conn.close()


# UPLOAD PYTHON FILE

@app.route("/api/upload", methods=["POST"])
def upload_file():
    user_id = get_current_user()

    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    if "file" not in request.files:
        return jsonify({"error": "No file selected"}), 400

    file = request.files["file"]

    if not file.filename or not file.filename.lower().endswith(".py"):
        return jsonify({"error": "Only Python files allowed"}), 400

    filename = secure_filename(file.filename)

    if not filename:
        return jsonify({"error": "Invalid filename"}), 400

    file_id = str(uuid.uuid4())
    saved_path = os.path.join(UPLOAD_DIR, file_id + ".py")

    conn = None

    try:
        file.save(saved_path)

        if os.path.getsize(saved_path) > MAX_FILE_SIZE:
            os.remove(saved_path)
            return jsonify({
                "error": "Maximum file size is 50 MB"
            }), 413

        conn = get_db()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.app_files
                (id, user_id, filename, storage_path)
                VALUES (%s, %s, %s, %s)
                """,
                (file_id, user_id, filename, saved_path)
            )

        conn.commit()

        return jsonify({
            "success": True,
            "message": "Python file uploaded",
            "file": {
                "id": file_id,
                "name": filename
            }
        }), 201

    except Exception:
        if conn:
            conn.rollback()

        if os.path.exists(saved_path):
            os.remove(saved_path)

        app.logger.exception("Upload failed")
        return jsonify({"error": "Upload failed"}), 503

    finally:
        if conn:
            conn.close()


# LIST USER FILES

@app.route("/api/files", methods=["GET"])
def list_files():
    user_id = get_current_user()

    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    conn = None

    try:
        conn = get_db()

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, filename, created_at
                FROM public.app_files
                WHERE user_id = %s
                ORDER BY created_at DESC
                """,
                (user_id,)
            )

            rows = cur.fetchall()

        files = []

        for row in rows:
            files.append({
                "id": str(row["id"]),
                "name": row["filename"],
                "uploaded_at": row["created_at"].isoformat()
            })

        return jsonify({"files": files})

    except Exception:
        app.logger.exception("File listing failed")
        return jsonify({"error": "Database error"}), 503

    finally:
        if conn:
            conn.close()


# DELETE USER FILE

@app.route("/api/files/<file_id>", methods=["DELETE"])
def delete_file(file_id):
    user_id = get_current_user()

    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    conn = None

    try:
        conn = get_db()

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT storage_path
                FROM public.app_files
                WHERE id = %s AND user_id = %s
                """,
                (file_id, user_id)
            )

            item = cur.fetchone()

            if not item:
                return jsonify({"error": "File not found"}), 404

            cur.execute(
                """
                DELETE FROM public.app_files
                WHERE id = %s AND user_id = %s
                """,
                (file_id, user_id)
            )

        conn.commit()

        path = os.path.realpath(item["storage_path"])
        safe_dir = os.path.realpath(UPLOAD_DIR) + os.sep

        if path.startswith(safe_dir) and os.path.isfile(path):
            os.remove(path)

        return jsonify({
            "success": True,
            "message": "File deleted"
        })

    except Exception:
        if conn:
            conn.rollback()

        app.logger.exception("Delete failed")
        return jsonify({"error": "Database error"}), 503

    finally:
        if conn:
            conn.close()


# FILE SIZE ERROR

@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "error": "Maximum upload size is 50 MB"
    }), 413


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
