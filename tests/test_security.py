from app.security import CredentialCipher


def test_credential_cipher_roundtrip() -> None:
    cipher = CredentialCipher("secret")

    encrypted = cipher.encrypt("password")

    assert encrypted != "password"
    assert cipher.decrypt(encrypted) == "password"
