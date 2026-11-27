# AuthSphere Platform

AuthSphere is an enterprise user authentication and identity management service.

## Architecture Overview
The platform provides identity verification, session management, and credential hashing.
It connects to a central SQL database for persistent user records and uses a decoupled service layer.

## Key Modules
- `auth.py`: Token verification, password hashing with bcrypt, and login handlers.
- `services/user_service.py`: User lifecycle management, lookup, and profile persistence.
- `database.py`: SQLAlchemy database connection engine and connection pooling.
- `cache.py`: High-throughput caching layer for active sessions.
