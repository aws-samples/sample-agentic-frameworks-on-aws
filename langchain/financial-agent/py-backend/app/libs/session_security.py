"""
Session ownership and per-session file storage for the Financial Agent sample.

This sample is a single-user, local demo: it has no user accounts and binds to
the loopback interface by default. To stop one browser session from reading
another session's data, the backend:

* issues every session ID itself, using an unguessable random token, and
  rejects session IDs it did not issue;
* stores each session's generated documents in a private sub-folder of
  ``downloads/`` and only serves files from the caller's own folder.

A session ID only scopes data to one browser session. It does not prove who
the user is. Before you deploy this sample anywhere other people can reach,
put real user authentication in front of it (for example Amazon Cognito) and
tie sessions to the signed-in user.
"""

import hashlib
import logging
import os
import re
import secrets
import time
from typing import Iterable, Optional

from fastapi import Header, HTTPException

logger = logging.getLogger("session_security")

SESSION_HEADER = "X-Session-Id"

# py-backend/downloads
DOWNLOADS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "downloads",
)
# The Word Generator MCP server writes new documents here. The backend then
# moves each one into the folder of the session that asked for it. Files in
# this folder are never served.
STAGING_DIR = os.path.join(DOWNLOADS_DIR, ".staging")

# How long generated documents are kept before they are deleted.
DOWNLOAD_RETENTION_SECONDS = int(float(os.getenv("DOWNLOAD_RETENTION_HOURS", "24")) * 3600)

ALLOWED_EXTENSIONS = (".docx", ".pdf", ".txt")

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$")
_DOWNLOAD_LINK_RE = re.compile(r"/api/files/download/([A-Za-z0-9][A-Za-z0-9._-]{0,254})")

# Session IDs issued by this process. They live in memory only, like the
# conversation memory, so they are all invalid after a restart.
_issued_sessions: set = set()

os.makedirs(STAGING_DIR, exist_ok=True)


def issue_session_id() -> str:
    """Create and register a new unguessable session ID."""
    session_id = secrets.token_urlsafe(32)
    _issued_sessions.add(session_id)
    return session_id


def is_valid_session(session_id: Optional[str]) -> bool:
    return bool(session_id) and session_id in _issued_sessions


def require_session(
    x_session_id: Optional[str] = Header(default=None, alias=SESSION_HEADER),
) -> str:
    """FastAPI dependency: reject requests that lack a session ID issued by this server."""
    if not is_valid_session(x_session_id):
        raise HTTPException(status_code=401, detail="Missing or invalid session")
    return x_session_id


def is_safe_filename(filename: str) -> bool:
    """True for a bare file name (no path parts) with an allowed extension."""
    return (
        bool(_SAFE_FILENAME_RE.match(filename))
        and ".." not in filename
        and filename.lower().endswith(ALLOWED_EXTENSIONS)
    )


def get_session_downloads_dir(session_id: str, create: bool = False) -> str:
    """Return this session's private downloads folder.

    The folder name is a hash of the session ID, so the token itself never
    appears on disk.
    """
    folder = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]
    path = os.path.join(DOWNLOADS_DIR, folder)
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def resolve_session_file(session_id: str, filename: str) -> Optional[str]:
    """Return the path of a regular file in this session's folder, or None.

    Rejects unsafe names, symbolic links and anything outside the session's folder.
    """
    if not is_safe_filename(filename):
        return None
    session_dir = os.path.realpath(get_session_downloads_dir(session_id))
    # Normalize, then confirm the path is still inside the session folder.
    path = os.path.normpath(os.path.join(session_dir, filename))
    if not path.startswith(session_dir + os.sep):
        return None
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    if os.path.dirname(os.path.realpath(path)) != session_dir:
        return None
    return path


def list_session_files(session_id: str) -> Iterable[str]:
    session_dir = get_session_downloads_dir(session_id)
    if not os.path.isdir(session_dir):
        return []
    return [
        name for name in os.listdir(session_dir)
        if resolve_session_file(session_id, name) is not None
    ]


def claim_generated_files(session_id: str, texts: Iterable[str]) -> None:
    """Move documents named in Word Generator tool results from staging into this session's folder.

    Only pass tool results that this session's own agent run produced. Each
    staged file name has a random suffix, so another session cannot guess it.
    """
    if not is_valid_session(session_id):
        logger.warning("Not claiming generated files for an unknown session")
        return

    cleanup_expired_downloads()
    names = {name for text in texts for name in _DOWNLOAD_LINK_RE.findall(text or "")}
    for name in names:
        if not is_safe_filename(name):
            continue
        src = os.path.join(STAGING_DIR, name)
        if os.path.islink(src) or not os.path.isfile(src):
            continue
        dest = os.path.join(get_session_downloads_dir(session_id, create=True), name)
        os.replace(src, dest)
        logger.info(f"Stored generated document {name} for its session")


def cleanup_expired_downloads(max_age_seconds: int = DOWNLOAD_RETENTION_SECONDS) -> int:
    """Delete generated documents older than the retention period. Returns the number deleted."""
    removed = 0
    cutoff = time.time() - max_age_seconds
    if not os.path.isdir(DOWNLOADS_DIR):
        return removed
    for root, dirs, files in os.walk(DOWNLOADS_DIR, topdown=False):
        for name in files:
            path = os.path.join(root, name)
            try:
                if os.path.islink(path) or os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    removed += 1
            except OSError as e:
                logger.warning(f"Could not remove expired download {path}: {e}")
        if root not in (DOWNLOADS_DIR, STAGING_DIR) and not os.listdir(root):
            try:
                os.rmdir(root)
            except OSError:
                pass
    if removed:
        logger.info(f"Removed {removed} expired generated document(s)")
    return removed
