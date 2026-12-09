import os
import json
import uuid
import hmac
from datetime import datetime, timezone

from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.utils import secure_filename
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

app = Flask(__name__)

FRONTEND = "https://jensksnndjdndkdn-arch.github.io"

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": [FRONTEND],
            "allow_headers": ["Content-Type", "Authorization"],
            "methods": ["GET", "POST", "DELETE", "OPTIONS"]
        }
    }
)

MAX_FILE_SIZE = 50 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = 51 * 1024 * 1024

UPLOAD_DIR = "/tmp/techz_jatin_uploads"
DATA_FILE = "/tmp/techz_jatin_files.json"

os.makedirs(UPLOAD_DIR, exist_ok=True)


def load_files():
    try:
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_files(files):
    with open(DATA_FILE, "w") as f:
        json.dump(files, f)


def get_serializer():
    secret = os.environ.get("UPLOAD_TOKEN")
    if not secret:
        raise RuntimeError("UPLOAD_TOKEN is missing")

    return URLSafeTimedSerializer(
        secret_key=secret,
        salt="techz-jatin-vps-session-v1"
    )


def verify_session():
    auth = request.headers.get("Authorization", "")

    if not auth.startswith("Bearer "):
        return False

    try:
        get_serializer().loads(
            auth[7:],
            max_age=12 * 60 * 60
        )
        return True
    except (BadSignature, SignatureExpired, RuntimeError):
        return False


@app.route("/")
def home():
    return jsonify({
        "status": "online",
        "project": "Techz Jatin VPS",
        "message": "Backend is running!"
    })


@app.route("/health")
def health():
    return jsonify({
        "healthy": True,
        "project": "Techz Jatin VPS"
    })


@app.route("/api/login", methods=["POST"])
def login():
    expected = os.environ.get("UPLOAD_TOKEN")

    if not expected:
        return jsonify({"error": "Server key not configured"}), 500

    data = request.get_json(silent=True) or {}
    supplied = str(data.get("key", ""))

    if not hmac.compare_digest(supplied, expected):
        return jsonify({"error": "Invalid API Key"}), 401

    session = get_serializer().dumps({"authorized": True})

    return jsonify({
        "success": True,
        "session": session,
        "expires_in": 43200
    })


@app.route("/api/upload", methods=["POST"])
def upload_file():
    if not verify_session():
        return jsonify({"error": "Session expired or unauthorized"}), 401

    if "file" not in request.files:
        return jsonify({"error": "No file selected"}), 400

    file = request.files["file"]

    if not file.filename or not file.filename.lower().endswith(".py"):
        return jsonify({"error": "Only Python files allowed"}), 400

    filename = secure_filename(file.filename)

    if not filename:
        return jsonify({"error": "Invalid filename"}), 400

    files = load_files()

    if len(files) >= 20:
        return jsonify({"error": "Storage limit reached"}), 400

    file_id = str(uuid.uuid4())
    saved_path = os.path.join(UPLOAD_DIR, file_id + ".py")

    file.save(saved_path)

    if os.path.getsize(saved_path) > MAX_FILE_SIZE:
        os.remove(saved_path)
        return jsonify({"error": "Maximum file size is 50 MB"}), 413

    item = {
        "id": file_id,
        "name": filename,
        "uploaded_at": datetime.now(timezone.utc).isoformat()
    }

    files.append(item)
    save_files(files)

    return jsonify({
        "success": True,
        "message": "Python file uploaded",
        "file": item
    }), 201


@app.route("/api/files", methods=["GET"])
def list_files():
    if not verify_session():
        return jsonify({"error": "Unauthorized"}), 401

    return jsonify({"files": load_files()})


@app.route("/api/files/<file_id>", methods=["DELETE"])
def delete_file(file_id):
    if not verify_session():
        return jsonify({"error": "Unauthorized"}), 401

    files = load_files()
    item = next((x for x in files if x["id"] == file_id), None)

    if not item:
        return jsonify({"error": "File not found"}), 404

    path = os.path.join(UPLOAD_DIR, file_id + ".py")

    if os.path.exists(path):
        os.remove(path)

    files.remove(item)
    save_files(files)

    return jsonify({
        "success": True,
        "message": "File deleted"
    })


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
