from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.models import Profile, User
from offerpilot.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from offerpilot.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    if db.query(User).filter((User.email == body.email) | (User.username == body.username)).first():
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": "邮箱或用户名已存在"})
    user = User(
        email=body.email.lower(),
        username=body.username,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id, payload={}, summary="新用户，尚无求职摘要。"))
    db.commit()
    db.refresh(user)
    token = create_access_token(str(user.id), {"email": user.email, "username": user.username})
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"code": "E_VALIDATION", "message": "邮箱或密码错误"})
    token = create_access_token(str(user.id), {"email": user.email, "username": user.username})
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
