from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.core.config import ACCESS_TOKEN_MINUTES, required

ALGORITHM = "HS256"
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def create_access_token(user_id: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    return jwt.encode(
        {"sub": user_id, "exp": expires},
        required("JWT_SECRET_KEY"),
        algorithm=ALGORITHM,
    )


def decode_access_token(token: str) -> str:
    try:
        subject = jwt.decode(
            token, required("JWT_SECRET_KEY"), algorithms=[ALGORITHM]
        ).get("sub")
        if not isinstance(subject, str) or not subject:
            raise ValueError("Token does not contain a valid user")
        return subject
    except JWTError as exc:
        raise ValueError("Invalid or expired access token") from exc
