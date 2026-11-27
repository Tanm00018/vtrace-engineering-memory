from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from auth import AuthService
from services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["Authentication"])

class LoginRequest(BaseModel):
    username: str
    password: str

@router.post("/login")
def login_endpoint(payload: LoginRequest):
    user_service = UserService()
    auth_service = AuthService(user_service=user_service)
    result = auth_service.login(payload.username, payload.password)
    if not result:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return result
