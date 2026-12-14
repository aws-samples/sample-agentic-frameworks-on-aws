from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
import os
import logging

from app.libs.session_security import (
    DOWNLOADS_DIR,
    is_safe_filename,
    list_session_files,
    require_session,
    resolve_session_file,
)

logger = logging.getLogger("file_download")

router = APIRouter()

MEDIA_TYPES = {
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.pdf': 'application/pdf',
    '.txt': 'text/plain'
}


@router.get("/download/{filename}")
async def download_file(filename: str, session_id: str = Depends(require_session)):
    """
    Download a document generated for the caller's session.

    Args:
        filename: Name of the file to download
    """
    try:
        if not is_safe_filename(filename):
            raise HTTPException(status_code=400, detail="Invalid filename")

        # Only files in the caller's own session folder are served.
        file_path = resolve_session_file(session_id, filename)
        if not file_path:
            raise HTTPException(status_code=404, detail="File not found")

        file_ext = os.path.splitext(filename)[1].lower()
        media_type = MEDIA_TYPES.get(file_ext, 'application/octet-stream')

        logger.info(f"Serving file download: {filename}")

        return FileResponse(
            path=file_path,
            media_type=media_type,
            filename=filename
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error serving file download: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/list")
async def list_available_files(session_id: str = Depends(require_session)):
    """
    List the documents generated for the caller's session.
    """
    try:
        files = []
        for filename in list_session_files(session_id):
            file_stats = os.stat(resolve_session_file(session_id, filename))
            files.append({
                'filename': filename,
                'size': file_stats.st_size,
                'created': file_stats.st_ctime,
                'modified': file_stats.st_mtime
            })

        # Sort by modification time (newest first)
        files.sort(key=lambda x: x['modified'], reverse=True)

        return {'files': files}

    except Exception as e:
        logger.error(f"Error listing files: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")


def get_downloads_directory():
    """Get the root downloads directory path (each session has its own sub-folder)."""
    return DOWNLOADS_DIR
