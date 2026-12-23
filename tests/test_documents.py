"""Tests for document SHA-256 integrity, upload type/size limits, and safe filenames."""

from __future__ import annotations

import hashlib
import io

from backend.extensions import db
from backend.models import Document
from tests.conftest import TEST_PASSWORDS, api_post, login_with_mfa


def test_document_sha256_integrity_and_download(app):
    manager_c = app.test_client()
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    content = b"Invoice #104\nTotal: Rs 1850\n"
    expected_sha = hashlib.sha256(content).hexdigest()

    up = api_post(
        manager_c,
        "/api/documents",
        data={"file": (io.BytesIO(content), "invoice 104.pdf"), "level": "Public"},
    )
    assert up.status_code == 201
    doc = up.get_json()["document"]
    assert doc["sha256"] == expected_sha
    assert doc["filename"] == "invoice_104.pdf"

    with app.app_context():
        db_doc = db.session.get(Document, doc["id"])
        assert db_doc.stored_name != "invoice_104.pdf"
        assert db_doc.stored_name.endswith(".pdf")

    dl = manager_c.get(f"/api/documents/{doc['id']}/download")
    assert dl.status_code == 200
    assert dl.data == content

    ok_check = api_post(
        manager_c,
        f"/api/documents/{doc['id']}/check",
        data={"file": (io.BytesIO(content), "copy.pdf")},
    )
    assert ok_check.status_code == 200
    assert ok_check.get_json()["match"] is True
    assert ok_check.get_json()["stored_sha256"] == expected_sha
    assert ok_check.get_json()["given_sha256"] == expected_sha

    tampered_content = b"Invoice #104\nTotal: Rs 9999\n"
    bad_check = api_post(
        manager_c,
        f"/api/documents/{doc['id']}/check",
        data={"file": (io.BytesIO(tampered_content), "tampered.pdf")},
    )
    assert bad_check.status_code == 200
    assert bad_check.get_json()["match"] is False
    assert bad_check.get_json()["given_sha256"] == hashlib.sha256(tampered_content).hexdigest()


def test_document_upload_type_size_and_filename_limits(app):
    manager_c = app.test_client()
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    # Disallowed executable / script extensions rejected.
    for bad_name in ("payload.exe", "evil.html", "script.js", "shell.py", "pic.svg"):
        r = api_post(
            manager_c,
            "/api/documents",
            data={"file": (io.BytesIO(b"bad"), bad_name), "level": "Public"},
        )
        assert r.status_code == 400, bad_name

    # Path traversal filename blocked.
    trav = api_post(
        manager_c,
        "/api/documents",
        data={"file": (io.BytesIO(b"bad"), "../../etc/passwd.txt"), "level": "Public"},
    )
    assert trav.status_code == 400

    # Oversized upload rejected (lower MAX_DOCUMENT_SIZE temporarily).
    app.config["MAX_DOCUMENT_SIZE"] = 100
    big = api_post(
        manager_c,
        "/api/documents",
        data={"file": (io.BytesIO(b"A" * 101), "big.txt"), "level": "Public"},
    )
    assert big.status_code == 400
