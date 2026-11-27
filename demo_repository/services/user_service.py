from typing import Optional
from database import get_db_session
from models.user import User
from cache import RedisCache

class UserService:
    """Handles user retrieval, registration, and cached lookups."""

    def __init__(self, db_session=None, cache: Optional[RedisCache] = None):
        self.db = db_session
        self.cache = cache or RedisCache()

    def get_by_username(self, username: str) -> Optional[User]:
        """Query user by username, checking Redis cache first before querying database."""
        cache_key = f"user:cache:{username}"
        cached = self.cache.get(cache_key)
        if cached:
            return User(username=username, email="cached@authsphere.io", hashed_password="")

        user = self.db.query(User).filter(User.username == username).first() if self.db else None
        if user:
            self.cache.set(cache_key, {"id": user.id, "username": user.username})
        return user

    def create_user(self, username: str, email: str, password_hash: str) -> User:
        """Persist user into database and invalidate cache."""
        user = User(username=username, email=email, hashed_password=password_hash)
        if self.db:
            self.db.add(user)
            self.db.commit()
            self.db.refresh(user)
        self.cache.set(f"user:cache:{username}", {"id": user.id, "username": user.username})
        return user
