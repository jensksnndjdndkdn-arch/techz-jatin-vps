import os
import json
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.utils import secure_filename

app = Flask(__name__)

CORS(app, origins=[
    "https://jensksnndjdndkdn-arch.github.io"
])

app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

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


@app.route("/api/upload", methods=["POST"])
def upload_file():
    token = os.environ.get("UPLOAD_TOKEN")

    if not token or request.headers.get("X-Upload-Token") != token:
        return jsonify({"error": "Unauthorized upload"}), 401

    if "file" not in request.files:
        return jsonify({"error": "No file selected"}), 400

    file = request.files["file"]

    if not file.filename.lower().endswith(".py"):
        return jsonify({"error": "Only Python files allowed"}), 400

    filename = secure_filename(file.filename)

    if not filename:
        return jsonify({"error": "Invalid filename"}), 400

    files = load_files()

    if len(files) >= 20:
        return jsonify({"error": "Storage limit reached"}), 400

    file_id = str(uuid.uuid4())
    saved_name = file_id + ".py"
    file.save(os.path.join(UPLOAD_DIR, saved_name))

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


@app.route("/api/files")
def list_files():
    return jsonify({
        "files": load_files()
    })


@app.route("/api/files/<file_id>", methods=["DELETE"])
def delete_file(file_id):
    token = os.environ.get("UPLOAD_TOKEN")

    if not token or request.headers.get("X-Upload-Token") != token:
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

    return jsonify({"success": True, "message": "File deleted"})


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({"error": "Maximum file size is 2 MB"}), 413


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
    
