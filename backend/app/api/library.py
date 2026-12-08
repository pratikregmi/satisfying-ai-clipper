from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.services.clip_library_service import build_library

router = APIRouter(prefix="/api/library", tags=["Library"])


@router.get("")
def get_library(db: Session = Depends(get_db)):
    """All videos with their generated Shorts and latest processing status.

    One request for the dashboard instead of two per video.
    """
    videos = build_library(db)
    return {"total": len(videos), "videos": videos}
