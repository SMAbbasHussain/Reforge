"""Authenticated encryption for user-supplied provider keys.

Reforge must store bring-your-own-key credentials so background workflows can
use them after the request that created them. The value is therefore encrypted
at rest with a server-held master key.

No third-party cryptography package is a project dependency, so the
construction is built from the standard library:

* a 32-byte master key, from ``CREDENTIAL_ENCRYPTION_KEY`` or a generated
  ``0600`` key file inside the data directory,
* ``scrypt`` (memory-hard) to derive a per-secret 64-byte key from a random
  16-byte salt,
* HMAC-SHA256 in counter mode as the keystream cipher,
* HMAC-SHA256 over version, salt, nonce and ciphertext as an encrypt-then-MAC
  authentication tag.

Tokens are self-describing and versioned:
``v1.<salt>.<nonce>.<ciphertext>.<tag>`` (URL-safe base64).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from pathlib import Path
from typing import Any

from reforge_api.settings import Settings, get_settings

TOKEN_VERSION = "v1"
_SALT_BYTES = 16
_NONCE_BYTES = 16
_KEY_BYTES = 32
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


class SecretStoreError(ValueError):
    """Raised when a stored secret cannot be decrypted or verified."""


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}")


def _derive(master: bytes, salt: bytes) -> tuple[bytes, bytes]:
    material = hashlib.scrypt(
        master,
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=64,
        maxmem=64 * 1024 * 1024,
    )
    return material[:32], material[32:]


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        blocks.extend(
            hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        )
        counter += 1
    return bytes(blocks[:length])


def _xor(data: bytes, stream: bytes) -> bytes:
    return bytes(left ^ right for left, right in zip(data, stream, strict=False))


def _read_or_create_key_file(path: Path) -> bytes:
    if path.exists():
        data = path.read_bytes()
        if len(data) >= _KEY_BYTES:
            return data[:_KEY_BYTES]
    path.parent.mkdir(parents=True, exist_ok=True)
    material = secrets.token_bytes(_KEY_BYTES)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        data = path.read_bytes()
        if len(data) >= _KEY_BYTES:
            return data[:_KEY_BYTES]
        path.write_bytes(material)
        return material
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(material)
    try:
        os.chmod(path, 0o600)
    except OSError:  # Windows honours read-only flags differently; best effort only.
        pass
    return material


def master_key(settings: Settings | None = None) -> bytes:
    """Return the configured master key, generating a local one when absent."""
    selected = settings or get_settings()
    configured = (selected.credential_encryption_key or "").strip()
    if configured:
        return hashlib.sha256(configured.encode("utf-8")).digest()
    key_file = Path(selected.credential_key_file or (Path(selected.data_dir) / "credential.key"))
    return _read_or_create_key_file(key_file)


class SecretBox:
    """Encrypt and decrypt provider API keys with a server-held master key."""

    def __init__(self, key: bytes) -> None:
        if len(key) < _KEY_BYTES:
            raise ValueError("secret box key must be at least 32 bytes")
        self._master = key[:_KEY_BYTES]

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> SecretBox:
        return cls(master_key(settings))

    def encrypt(self, plaintext: str) -> str:
        data = (plaintext or "").encode("utf-8")
        if not data:
            raise ValueError("cannot encrypt an empty secret")
        salt = secrets.token_bytes(_SALT_BYTES)
        nonce = secrets.token_bytes(_NONCE_BYTES)
        enc_key, mac_key = _derive(self._master, salt)
        ciphertext = _xor(data, _keystream(enc_key, nonce, len(data)))
        tag = hmac.new(
            mac_key,
            TOKEN_VERSION.encode() + salt + nonce + ciphertext,
            hashlib.sha256,
        ).digest()
        return ".".join(
            (
                TOKEN_VERSION,
                _b64encode(salt),
                _b64encode(nonce),
                _b64encode(ciphertext),
                _b64encode(tag),
            )
        )

    def decrypt(self, token: str) -> str:
        parts = str(token or "").split(".")
        if len(parts) != 5 or parts[0] != TOKEN_VERSION:
            raise SecretStoreError("secret token has an unsupported format")
        try:
            salt, nonce, ciphertext, tag = (_b64decode(part) for part in parts[1:])
        except Exception as exc:  # malformed base64 must never leak a partial secret
            raise SecretStoreError("secret token is malformed") from exc
        enc_key, mac_key = _derive(self._master, salt)
        expected = hmac.new(
            mac_key,
            TOKEN_VERSION.encode() + salt + nonce + ciphertext,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(expected, tag):
            raise SecretStoreError("secret token failed authentication")
        return _xor(ciphertext, _keystream(enc_key, nonce, len(ciphertext))).decode("utf-8")


def encrypt_secret(plaintext: str, settings: Settings | None = None) -> str:
    return SecretBox.from_settings(settings).encrypt(plaintext)


def decrypt_secret(token: str, settings: Settings | None = None) -> str:
    return SecretBox.from_settings(settings).decrypt(token)


def key_hint(api_key: str) -> str:
    """A non-reversible display hint (never the secret itself)."""
    cleaned = (api_key or "").strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"


def mask_credential(_: Any) -> str:
    return "••••••••"
