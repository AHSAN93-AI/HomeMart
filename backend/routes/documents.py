"""Document management routes with clearance enforcement, safe filenames, and SHA-256 integrity."""

from __future__ import annotations

import hmac
import uuid
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request, send_file

from backend.crypto_utils import sha256_hex
from backend.extensions import db
from backend.models import CLEARANCE_LEVELS, Document
from backend.security import (
    append_audit,
    create_alert,
    has_clearance,
    require_auth,
)
from backend.validators import validate_safe_document_filename

documents_bp = Blueprint("documents", __name__, url_prefix="/api")


def _resolve_upload_path(stored_name: str) -> Path:
    upload_dir = Path(current_app.config["UPLOAD_DIR"]).resolve()
    target = (upload_dir / stored_name).resolve()
    if target.parent != upload_dir:
        raise ValueError("Resolved upload path escapes upload directory")
    return target


@documents_bp.get("/documents")
@require_auth()
def list_documents():
    docs = Document.query.order_by(Document.id.desc()).all()
    visible = [d.to_dict() for d in docs if has_clearance(g.current_user, d.level)]
    return jsonify({"documents": visible})


@documents_bp.post("/documents")
@require_auth()
def upload_document():
    level = request.form.get("level")
    if level not in CLEARANCE_LEVELS:
        return jsonify({"error": f"Security level must be one of: {', '.join(CLEARANCE_LEVELS)}"}), 400

    if not has_clearance(g.current_user, level):
        create_alert(
            "forbidden_access",
            "high",
            f"User '{g.current_user.username}' ({g.current_user.clearance}) attempted to upload '{level}' document",
        )
        append_audit(
            "forbidden_access",
            target=f"document:upload:{level}",
            detail=f"Clearance '{g.current_user.clearance}' cannot upload '{level}'",
        )
        db.session.commit()
        return jsonify({"error": "Forbidden: clearance too low for selected document level"}), 403

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Document file is required"}), 400

    try:
        safe_filename = validate_safe_document_filename(upload.filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    max_size = current_app.config["MAX_DOCUMENT_SIZE"]
    raw_bytes = upload.read(max_size + 1)
    if not raw_bytes:
        return jsonify({"error": "Uploaded file is empty"}), 400
    if len(raw_bytes) > max_size:
        return jsonify({"error": f"File exceeds maximum size limit of {max_size} bytes"}), 400

    ext = Path(safe_filename).suffix.lower()
    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = _resolve_upload_path(stored_name)
    dest_path.write_bytes(raw_bytes)

    digest = sha256_hex(raw_bytes)
    doc = Document(
        filename=safe_filename,
        stored_name=stored_name,
        level=level,
        sha256=digest,
        size_bytes=len(raw_bytes),
        uploaded_by=g.current_user.id,
    )
    db.session.add(doc)
    db.session.flush()
    append_audit(
        "document_uploaded",
        target=f"document:{doc.id}",
        detail=f"filename={safe_filename}, level={level}, sha256={digest}",
    )
    db.session.commit()
    return jsonify({"document": doc.to_dict()}), 201


@documents_bp.get("/documents/<int:doc_id>/download")
@require_auth()
def download_document(doc_id: int):
    doc = db.session.get(Document, doc_id)
    if doc is None:
        return jsonify({"error": "Document not found"}), 404

    if not has_clearance(g.current_user, doc.level):
        create_alert(
            "forbidden_access",
            "high",
            f"User '{g.current_user.username}' ({g.current_user.clearance}) attempted to download {doc.level} document #{doc.id}",
        )
        append_audit(
            "forbidden_access",
            target=f"document:{doc.id}",
            detail=f"Clearance '{g.current_user.clearance}' denied access to '{doc.level}' document",
        )
        db.session.commit()
        return jsonify({"error": "Forbidden: insufficient clearance"}), 403

    file_path = _resolve_upload_path(doc.stored_name)
    if not file_path.is_file():
        return jsonify({"error": "Stored document file missing"}), 404

    append_audit(
        "document_downloaded",
        target=f"document:{doc.id}",
        detail=f"filename={doc.filename}, level={doc.level}",
    )
    db.session.commit()
    return send_file(file_path, as_attachment=True, download_name=doc.filename)


@documents_bp.post("/documents/<int:doc_id>/check")
@require_auth()
def check_document_integrity(doc_id: int):
    doc = db.session.get(Document, doc_id)
    if doc is None:
        return jsonify({"error": "Document not found"}), 404

    if not has_clearance(g.current_user, doc.level):
        create_alert(
            "forbidden_access",
            "high",
            f"User '{g.current_user.username}' ({g.current_user.clearance}) attempted integrity check on {doc.level} document #{doc.id}",
        )
        append_audit(
            "forbidden_access",
            target=f"document:{doc.id}",
            detail=f"Clearance '{g.current_user.clearance}' denied integrity check on '{doc.level}'",
        )
        db.session.commit()
        return jsonify({"error": "Forbidden: insufficient clearance"}), 403

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "File copy is required for integrity check"}), 400

    max_size = current_app.config["MAX_DOCUMENT_SIZE"]
    raw_bytes = upload.read(max_size + 1)
    if len(raw_bytes) > max_size:
        return jsonify({"error": f"File exceeds maximum size limit of {max_size} bytes"}), 400

    given_sha256 = sha256_hex(raw_bytes)
    match = hmac.compare_digest(doc.sha256, given_sha256)
    append_audit(
        "document_checked",
        target=f"document:{doc.id}",
        detail=f"match={match}, given_sha256={given_sha256}",
    )
    db.session.commit()
    return jsonify(
        {
            "match": match,
            "stored_sha256": doc.sha256,
            "given_sha256": given_sha256,
        }
    )
