import os
import secrets
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes, padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from passlib.context import CryptContext

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=14)


@dataclass
class DecryptionHint:
    cipher: str
    key: str
    encoding: str
    hint: str


# ---------------------------------------------------------------------------
# Caesar
# ---------------------------------------------------------------------------

def _caesar_shift(key_hex: str) -> int:
    if len(key_hex) < 2:
        raise ValueError("caesar key must be at least 1 byte (2 hex chars)")
    b = bytes.fromhex(key_hex[:2])
    return b[0] % 25 + 1  # range 1-25, matches Go: int(b[0])%25 + 1


def _apply_caesar(text: str, shift: int) -> str:
    result = []
    for ch in text:
        if "a" <= ch <= "z":
            result.append(chr(ord("a") + (ord(ch) - ord("a") + shift) % 26))
        elif "A" <= ch <= "Z":
            result.append(chr(ord("A") + (ord(ch) - ord("A") + shift) % 26))
        else:
            result.append(ch)
    return "".join(result)


# ---------------------------------------------------------------------------
# Vigenere
# ---------------------------------------------------------------------------

def _derive_keyword(key_hex: str) -> str:
    key_bytes = bytes.fromhex(key_hex)
    if not key_bytes:
        raise ValueError("vigenere key must not be empty")
    return "".join(chr(ord("a") + b % 26) for b in key_bytes)


def _encrypt_vigenere(plaintext: str, keyword: str) -> str:
    if not keyword:
        return plaintext
    key_runes = list(keyword.lower())
    result = []
    ki = 0
    for ch in plaintext:
        shift = ord(key_runes[ki % len(key_runes)]) - ord("a")
        if "a" <= ch <= "z":
            result.append(chr(ord("a") + (ord(ch) - ord("a") + shift) % 26))
            ki += 1
        elif "A" <= ch <= "Z":
            result.append(chr(ord("A") + (ord(ch) - ord("A") + shift) % 26))
            ki += 1
        else:
            result.append(ch)
    return "".join(result)


def _decrypt_vigenere(ciphertext: str, keyword: str) -> str:
    if not keyword:
        return ciphertext
    key_runes = list(keyword.lower())
    result = []
    ki = 0
    for ch in ciphertext:
        shift = ord(key_runes[ki % len(key_runes)]) - ord("a")
        if "a" <= ch <= "z":
            result.append(chr(ord("a") + (ord(ch) - ord("a") - shift + 26) % 26))
            ki += 1
        elif "A" <= ch <= "Z":
            result.append(chr(ord("A") + (ord(ch) - ord("A") - shift + 26) % 26))
            ki += 1
        else:
            result.append(ch)
    return "".join(result)


# ---------------------------------------------------------------------------
# XOR
# ---------------------------------------------------------------------------

def _encrypt_xor(plaintext: str, key: bytes) -> str:
    data = plaintext.encode("utf-8")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data)).hex()


def _decrypt_xor(ciphertext_hex: str, key: bytes) -> str:
    data = bytes.fromhex(ciphertext_hex)
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data)).decode("utf-8")


# ---------------------------------------------------------------------------
# AES-128-GCM
# ---------------------------------------------------------------------------

def _encrypt_aes128gcm(plaintext: str, key_hex: str) -> str:
    key_bytes = bytes.fromhex(key_hex)
    if len(key_bytes) < 16:
        raise ValueError("aes-128-gcm key must be at least 16 bytes")
    key = key_bytes[:16]
    nonce = os.urandom(12)
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return (nonce + ct).hex()


def _decrypt_aes128gcm(ciphertext_hex: str, key_hex: str) -> str:
    key_bytes = bytes.fromhex(key_hex)
    if len(key_bytes) < 16:
        raise ValueError("aes-128-gcm key must be at least 16 bytes")
    key = key_bytes[:16]
    data = bytes.fromhex(ciphertext_hex)
    if len(data) < 12:
        raise ValueError("ciphertext too short: missing nonce")
    nonce, ct = data[:12], data[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ct, None).decode()


# ---------------------------------------------------------------------------
# AES-256-CBC
# ---------------------------------------------------------------------------

def _encrypt_aes256cbc(plaintext: str, key_hex: str) -> str:
    key = bytes.fromhex(key_hex)
    if len(key) != 32:
        raise ValueError("aes-256-cbc key must be exactly 32 bytes")
    iv = os.urandom(16)
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(plaintext.encode()) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    encryptor = cipher.encryptor()
    ct = encryptor.update(padded) + encryptor.finalize()
    return (iv + ct).hex()


def _decrypt_aes256cbc(ciphertext_hex: str, key_hex: str) -> str:
    key = bytes.fromhex(key_hex)
    if len(key) != 32:
        raise ValueError("aes-256-cbc key must be exactly 32 bytes")
    data = bytes.fromhex(ciphertext_hex)
    if len(data) < 16:
        raise ValueError("ciphertext too short: missing IV")
    iv, ct = data[:16], data[16:]
    if len(ct) % 16 != 0:
        raise ValueError("ciphertext length is not a multiple of block size")
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(ct) + decryptor.finalize()
    unpadder = sym_padding.PKCS7(128).unpadder()
    return (unpadder.update(padded) + unpadder.finalize()).decode()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def encrypt(plaintext: str, cipher_type: str, key_hex: str) -> str:
    if cipher_type == "caesar":
        shift = _caesar_shift(key_hex)
        return _apply_caesar(plaintext, shift)
    if cipher_type == "vigenere":
        keyword = _derive_keyword(key_hex)
        return _encrypt_vigenere(plaintext, keyword)
    if cipher_type == "xor":
        key = bytes.fromhex(key_hex)
        if not key:
            raise ValueError("xor key must not be empty")
        return _encrypt_xor(plaintext, key)
    if cipher_type == "aes-128-gcm":
        return _encrypt_aes128gcm(plaintext, key_hex)
    if cipher_type == "aes-256-cbc":
        return _encrypt_aes256cbc(plaintext, key_hex)
    raise ValueError(f"unsupported cipher: {cipher_type}")


def decrypt(ciphertext: str, cipher_type: str, key_hex: str) -> str:
    if cipher_type == "caesar":
        shift = _caesar_shift(key_hex)
        return _apply_caesar(ciphertext, 26 - shift)
    if cipher_type == "vigenere":
        keyword = _derive_keyword(key_hex)
        return _decrypt_vigenere(ciphertext, keyword)
    if cipher_type == "xor":
        key = bytes.fromhex(key_hex)
        if not key:
            raise ValueError("xor key must not be empty")
        return _decrypt_xor(ciphertext, key)
    if cipher_type == "aes-128-gcm":
        return _decrypt_aes128gcm(ciphertext, key_hex)
    if cipher_type == "aes-256-cbc":
        return _decrypt_aes256cbc(ciphertext, key_hex)
    raise ValueError(f"unsupported cipher: {cipher_type}")


def get_cipher_info(cipher_type: str, key_hex: str) -> DecryptionHint:
    if cipher_type == "caesar":
        shift = _caesar_shift(key_hex)
        return DecryptionHint(
            cipher="caesar",
            key=str(shift),
            encoding="plaintext",
            hint="Caesar cipher; shift each letter back by the key value",
        )
    if cipher_type == "vigenere":
        keyword = _derive_keyword(key_hex)
        return DecryptionHint(
            cipher="vigenere",
            key=keyword,
            encoding="plaintext",
            hint="Vigenere cipher; use the key to reverse the substitution",
        )
    if cipher_type == "xor":
        return DecryptionHint(
            cipher="xor",
            key=key_hex,
            encoding="hex",
            hint="XOR cipher; hex-decode the ciphertext, XOR with key bytes (cycling)",
        )
    if cipher_type == "aes-128-gcm":
        if len(key_hex) < 32:
            raise ValueError("aes-128-gcm key must be at least 16 bytes (32 hex chars)")
        return DecryptionHint(
            cipher="aes-128-gcm",
            key=key_hex[:32],
            encoding="hex",
            hint="AES-128-GCM; first 12 bytes of hex output are the nonce",
        )
    if cipher_type == "aes-256-cbc":
        return DecryptionHint(
            cipher="aes-256-cbc",
            key=key_hex,
            encoding="hex",
            hint="AES-256-CBC with PKCS#7 padding; first 16 bytes of hex output are the IV",
        )
    raise ValueError(f"unsupported cipher: {cipher_type}")


def derive_witness_key(session_id: str, trait_answers: dict[str, str]) -> str:
    """Derive a 32-byte witness key (hex) using HKDF-SHA256. Matches Go exactly."""
    pairs = sorted(f"{k}={v}" for k, v in trait_answers.items())
    ikm = "\n".join(pairs).encode()
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=session_id.encode(),
        info=b"guesswho-witness-v1",
    )
    return hkdf.derive(ikm).hex()


def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def check_password_hash(password: str, hashed: str) -> bool:
    return _pwd_context.verify(password, hashed)
