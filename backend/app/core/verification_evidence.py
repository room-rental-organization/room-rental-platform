import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


_NONCE_LENGTH = 12
_AAD_PREFIX = b"room-rental-platform:verification-evidence:v1:"


def _encryption_key() -> bytes:
    setting = get_settings().verification_evidence_encryption_key
    if setting is None:
        raise RuntimeError(
            "VERIFICATION_EVIDENCE_ENCRYPTION_KEY must be configured.",
        )
    try:
        key = base64.urlsafe_b64decode(setting.get_secret_value())
    except (ValueError, binascii.Error) as exc:
        raise RuntimeError(
            "Verification evidence encryption key must be URL-safe base64.",
        ) from exc
    if len(key) != 32:
        raise RuntimeError(
            "Verification evidence encryption key must decode to 32 bytes.",
        )
    return key


def _associated_data(request_id: int) -> bytes:
    return _AAD_PREFIX + str(request_id).encode("ascii")


def encrypt_evidence(request_id: int, content: bytes) -> bytes:
    nonce = os.urandom(_NONCE_LENGTH)
    encrypted_content = AESGCM(_encryption_key()).encrypt(
        nonce,
        content,
        _associated_data(request_id),
    )
    return nonce + encrypted_content


def decrypt_evidence(request_id: int, encrypted_content: bytes) -> bytes:
    if len(encrypted_content) <= _NONCE_LENGTH:
        raise RuntimeError("Stored verification evidence is invalid.")
    nonce = encrypted_content[:_NONCE_LENGTH]
    ciphertext = encrypted_content[_NONCE_LENGTH:]
    try:
        return AESGCM(_encryption_key()).decrypt(
            nonce,
            ciphertext,
            _associated_data(request_id),
        )
    except InvalidTag as exc:
        raise RuntimeError("Stored verification evidence is invalid.") from exc
