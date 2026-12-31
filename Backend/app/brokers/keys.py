"""증권사 키를 잠근다. DB만 새어 나가도 읽을 수 없게, 잠그는 열쇠는 환경 변수에 둔다."""

from __future__ import annotations

import hashlib
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12


class KeyBox:
    def __init__(self, secret: str) -> None:
        self._cipher = AESGCM(hashlib.sha256(secret.encode()).digest())

    def seal(self, values: dict[str, str], *, user_id: int, broker: str) -> bytes:
        """누구의 어느 증권사 키인지를 함께 묶는다. 다른 사람의 줄에 옮겨 넣으면 열리지 않는다."""
        nonce = os.urandom(_NONCE_BYTES)
        return nonce + self._cipher.encrypt(nonce, json.dumps(values).encode(), _owner(user_id, broker))

    def open(self, sealed: bytes, *, user_id: int, broker: str) -> dict[str, str]:
        plain = self._cipher.decrypt(sealed[:_NONCE_BYTES], sealed[_NONCE_BYTES:], _owner(user_id, broker))
        return json.loads(plain)


def _owner(user_id: int, broker: str) -> bytes:
    return f"{user_id}:{broker}".encode()
