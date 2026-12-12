from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.memory.profile_store import load_profile
from offerpilot.models import User
from offerpilot.schemas import ProfileOut
from offerpilot.security import get_current_user

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileOut:
    payload, summary = load_profile(db, user.id)
    return ProfileOut(payload=payload, summary=summary)
