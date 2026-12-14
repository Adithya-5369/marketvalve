import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth import crypt, jwt

from security.auth import RateLimiter, verify_firebase_token

PROJECT = "demo-project"


@pytest.fixture(scope="module")
def keys():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.NoEncryption()).decode()
    pub = k.public_key().public_bytes(serialization.Encoding.PEM,
                                      serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return crypt.RSASigner.from_string(priv, key_id="kid1"), {"kid1": pub}


def _token(signer, **over):
    now = int(time.time())
    claims = {"iss": f"https://securetoken.google.com/{PROJECT}", "aud": PROJECT, "sub": "user-123",
              "iat": now, "exp": now + 3600, "auth_time": now}
    claims.update(over)
    return jwt.encode(signer, claims).decode()


def test_valid_token(keys):
    signer, certs = keys
    assert verify_firebase_token(_token(signer), certs=certs, project_id=PROJECT)["sub"] == "user-123"


@pytest.mark.parametrize("over", [
    {"aud": "other-project"},
    {"iss": "https://securetoken.google.com/other"},
    {"exp": int(time.time()) - 10},
    {"sub": ""},
])
def test_invalid_tokens_rejected(keys, over):
    signer, certs = keys
    with pytest.raises(Exception):
        verify_firebase_token(_token(signer, **over), certs=certs, project_id=PROJECT)


def test_token_signed_by_other_key_rejected(keys):
    _, certs = keys
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = other.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                               serialization.NoEncryption()).decode()
    forged = _token(crypt.RSASigner.from_string(priv, key_id="kid1"))
    with pytest.raises(Exception):
        verify_firebase_token(forged, certs=certs, project_id=PROJECT)


def test_rate_limiter_window():
    t = [0.0]
    rl = RateLimiter(limit=2, window_seconds=10, clock=lambda: t[0])
    assert rl.check("a")[0] and rl.check("a")[0]
    assert not rl.check("a")[0]
    assert rl.check("b")[0]          # independent keys
    t[0] = 10.1
    assert rl.check("a")[0]
