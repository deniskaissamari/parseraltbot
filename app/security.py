import base64
import hashlib

from cryptography.fernet import Fernet


class CredentialCipher:
    def __init__(self, secret: str) -> None:
        if not secret:
            raise ValueError("Credential secret must not be empty")

        key = hashlib.sha256(secret.encode("utf-8")).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(key))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, value: str) -> str:
        return self._fernet.decrypt(value.encode("ascii")).decode("utf-8")
