"""Shared PostgreSQL connection configuration for API and OCR code."""

import os

import psycopg2
from psycopg2.extras import RealDictCursor


def connect_database():
    """Open the configured PostgreSQL connection for API and OCR operations."""
    # Hosted services provide a single URL; local development can keep using
    # the individual DB_* settings without needing a separate code path.
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return psycopg2.connect(database_url, cursor_factory=RealDictCursor)

    return psycopg2.connect(
        dbname=os.getenv("DB_NAME", "paddle_OCR"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD") or os.getenv("DB_PASS", ""),
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        cursor_factory=RealDictCursor,
    )
