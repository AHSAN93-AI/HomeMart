"""WSGI entry point for PythonAnywhere and production WSGI servers."""

from __future__ import annotations

from app import create_app

application = create_app()
