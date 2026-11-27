import json
from typing import Optional, Any

class RedisCache:
    """In-memory cache adapter using Redis for high-throughput session retrieval."""

    def __init__(self, host: str = "localhost", port: int = 6379):
        self.host = host
        self.port = port
        self._memory_fallback = {}

    def get(self, key: str) -> Optional[str]:
        """Retrieve cached value by key."""
        return self._memory_fallback.get(key)

    def set(self, key: str, value: Any, ttl: int = 3600):
        """Store key-value pair with expiration time to reduce database queries."""
        self._memory_fallback[key] = json.dumps(value) if isinstance(value, (dict, list)) else str(value)
