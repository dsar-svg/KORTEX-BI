from base64 import urlsafe_b64decode
from datetime import datetime, timedelta, timezone
from os import urandom
from uuid import UUID

import jwt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pwdlib import PasswordHash

from app.core.config import settings

passwords = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = passwords.hash("kortex-invalid-account")
# Contexto fijo del formato v1. Los conectores existentes conservan su clave derivada.
_ERP_V1_INFO = bytes.fromhex("766572746963652d62692f6572702f6165732d67636d2f7631")


def jwt_key() -> str:
    key = settings().jwt_secret.get_secret_value()
    if len(key.encode()) < 32:
        raise RuntimeError("JWT_SECRET requiere al menos 32 bytes.")
    return key


def issue_token(user_id: UUID, credential_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(hours=8), "iss": "kortex", "cv": credential_version},
        jwt_key(),
        algorithm="HS256",
    )


def token_subject(token: str) -> tuple[UUID, int]:
    claims = jwt.decode(
        token, jwt_key(), algorithms=["HS256"], issuer="kortex",
        options={"require": ["sub", "iat", "exp", "iss"]},
    )
    return UUID(claims["sub"]), claims.get("cv", 0)


def erp_ciphers() -> tuple[Fernet, AESGCM]:
    encoded = settings().erp_fernet_key.get_secret_value().encode()
    fernet = Fernet(encoded)
    envelope_key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                        info=_ERP_V1_INFO).derive(urlsafe_b64decode(encoded))
    return fernet, AESGCM(envelope_key)


def encrypt_erp_key(secret: str, tenant_id: UUID) -> str:
    fernet, aes = erp_ciphers()
    nonce = urandom(12)
    payload = aes.encrypt(nonce, secret.encode(), tenant_id.bytes)
    return fernet.encrypt(b"v1" + nonce + payload).decode()


def decrypt_erp_key(token: str, tenant_id: UUID) -> str:
    fernet, aes = erp_ciphers()
    payload = fernet.decrypt(token.encode())
    if payload[:2] != b"v1" or len(payload) < 30:
        raise InvalidToken
    return aes.decrypt(payload[2:14], payload[14:], tenant_id.bytes).decode()
