import bcrypt
from datetime import datetime, timedelta
from typing import Optional
from services.user_service import UserService

class AuthService:
    """Core authentication provider managing login and password verification."""

    def __init__(self, user_service: UserService):
        self.user_service = user_service

    def hash_password(self, password: str) -> str:
        """Hash plain text password using bcrypt salt."""
        salt = bcrypt.gensalt()
        return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """Verify plain password against stored bcrypt hash."""
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

    def login(self, username: str, password: str) -> Optional[dict]:
        """Authenticate user credentials and issue session token."""
        user = self.user_service.get_by_username(username)
        if not user:
            return None
        if not self.verify_password(password, user.hashed_password):
            return None
        return {
            "user_id": user.id,
            "username": user.username,
            "authenticated_at": datetime.utcnow().isoformat(),
            "token": f"sph_{user.id}_{username}_token"
        }
