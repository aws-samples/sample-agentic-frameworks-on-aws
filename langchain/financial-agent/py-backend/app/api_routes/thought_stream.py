from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse
from ..libs.thought_stream import thought_handler
from ..libs.session_security import is_valid_session
import logging
import asyncio

logger = logging.getLogger("thought_stream_api")

router = APIRouter()

@router.get("/thoughts/{session_id}")
async def stream_thoughts(session_id: str):
    """Stream thought processes for a specific session"""
    try:
        logger.info("SSE connection request received")
        # Only stream thoughts for sessions this server issued.
        if not is_valid_session(session_id):
            logger.warning("SSE connection attempt for unknown session")
            raise HTTPException(status_code=404, detail="Session not found")
        if session_id not in thought_handler.thought_store.queues:
            thought_handler.register_session(session_id)
        else:
            logger.info(f"Valid session found with {thought_handler.thought_store.queues[session_id].qsize()} thoughts queued")
        
        return StreamingResponse(
            thought_handler.stream_generator(session_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no"
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error setting up thought stream: {e}")
        raise HTTPException(status_code=500, detail=f"Error setting up thought stream: {str(e)}")
