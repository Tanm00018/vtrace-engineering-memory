# AuthSphere Technical Architecture

## Component Interactions
1. `api/routes.py` receives user HTTP authentication requests.
2. `AuthService` delegates credentials verification to `UserService`.
3. `UserService` checks `RedisCache` first to minimize SQL queries.
4. Database queries hit `database.py` connection pool and `User` table.
5. `bcrypt` validates secure password hashes before issuing access tokens.
