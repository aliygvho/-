"""Secrets codec - mobile version (XOR only, no DPAPI)."""
import base64
import getpass
import hashlib
import hmac
import os
import platform
import struct
import sys
import uuid

_ENC_PREFIX = "enc:v1:"
_XOR_PREFIX = f"{_ENC_PREFIX}xor:"
_PLACEHOLDER_TOKEN = "YOUR_API_KEY"


def _is_placeholder_secret(value: str) -> bool:
    return _PLACEHOLDER_TOKEN in str(value or "")


def _build_machine_key() -> bytes:
    machine_fingerprint = "|".join([
        platform.node() or "",
        getpass.getuser() or "",
        str(uuid.getnode()),
        sys.platform,
    ])
    return hashlib.pbkdf2_hmac(
        "sha256",
        machine_fingerprint.encode("utf-8"),
        b"silkloom-secret-v1",
        120000,
        dklen=32,
    )


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    chunks = []
    counter = 0
    while sum(len(c) for c in chunks) < length:
        block = hashlib.sha256(key + nonce + struct.pack(">I", counter)).digest()
        chunks.append(block)
        counter += 1
    return b"".join(chunks)[:length]


def _xor_encrypt(plain_text: str) -> str:
    plain = plain_text.encode("utf-8")
    nonce = os.urandom(16)
    key = _build_machine_key()
    stream = _keystream(key, nonce, len(plain))
    cipher = bytes(p ^ s for p, s in zip(plain, stream))
    tag = hmac.new(key, nonce + cipher, hashlib.sha256).digest()
    payload = base64.b64encode(nonce + tag + cipher).decode("ascii")
    return f"{_XOR_PREFIX}{payload}"


def _xor_decrypt(cipher_text: str) -> str:
    raw = base64.b64decode(cipher_text.encode("ascii"))
    if len(raw) < 48:
        raise ValueError("invalid encrypted payload")
    nonce = raw[:16]
    tag = raw[16:48]
    cipher = raw[48:]

    key = _build_machine_key()
    expected_tag = hmac.new(key, nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("integrity check failed")

    stream = _keystream(key, nonce, len(cipher))
    plain = bytes(c ^ s for c, s in zip(cipher, stream))
    return plain.decode("utf-8")


def is_encrypted_secret(value: str) -> bool:
    return isinstance(value, str) and value.startswith(_ENC_PREFIX)


def encrypt_secret(value: str) -> str:
    text = str(value or "").strip()
    if not text or _is_placeholder_secret(text) or is_encrypted_secret(text):
        return text
    return _xor_encrypt(text)


def decrypt_secret(value: str) -> str:
    text = str(value or "").strip()
    if not text or _is_placeholder_secret(text):
        return text
    if not is_encrypted_secret(text):
        return ""
    try:
        if text.startswith(_XOR_PREFIX):
            return _xor_decrypt(text[len(_XOR_PREFIX):])
    except Exception:
        return ""
    return ""


def _transform_api_key_in_yaml(yaml_text: str, transform) -> str:
    try:
        import yaml
        config = yaml.safe_load(yaml_text) or {}
    except Exception:
        return yaml_text

    if not isinstance(config, dict):
        return yaml_text

    llm_cfg = config.get("llm")
    if not isinstance(llm_cfg, dict):
        return yaml_text

    api_key = llm_cfg.get("api_key")
    if not isinstance(api_key, str):
        return yaml_text

    llm_cfg["api_key"] = transform(api_key)
    return yaml.safe_dump(config, allow_unicode=True, sort_keys=False)


def encrypt_config_yaml(yaml_text: str) -> str:
    return _transform_api_key_in_yaml(yaml_text, encrypt_secret)


def decrypt_config_yaml(yaml_text: str) -> str:
    return _transform_api_key_in_yaml(yaml_text, decrypt_secret)