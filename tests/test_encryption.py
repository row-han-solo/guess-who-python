import pytest
from app.services import encryption as enc

TEST_KEY = "0102030405060708"
TEST_KEY16 = "00112233445566778899aabbccddeeff"
TEST_KEY32 = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"


class TestEncrypt:
    def test_caesar_shifts_letters(self):
        ct = enc.encrypt("abc", "caesar", TEST_KEY)
        assert ct != "abc"
        assert len(ct) == 3

    def test_vigenere_encrypts_plaintext(self):
        ct = enc.encrypt("Hello", "vigenere", TEST_KEY)
        assert ct
        assert ct != "Hello"

    def test_xor_produces_valid_hex(self):
        ct = enc.encrypt("Hello", "xor", TEST_KEY)
        assert ct
        bytes.fromhex(ct)  # must not raise

    def test_aes128gcm_produces_valid_hex(self):
        ct = enc.encrypt("Hello", "aes-128-gcm", TEST_KEY16)
        data = bytes.fromhex(ct)
        assert len(data) >= 12 + 16  # nonce (12) + tag (16)

    def test_aes128gcm_random_nonce(self):
        enc1 = enc.encrypt("Hello", "aes-128-gcm", TEST_KEY16)
        enc2 = enc.encrypt("Hello", "aes-128-gcm", TEST_KEY16)
        assert enc1 != enc2

    def test_aes256cbc_produces_valid_hex(self):
        ct = enc.encrypt("Hello", "aes-256-cbc", TEST_KEY32)
        data = bytes.fromhex(ct)
        assert len(data) >= 32  # IV (16) + one block (16)

    def test_aes256cbc_random_iv(self):
        enc1 = enc.encrypt("Hello", "aes-256-cbc", TEST_KEY32)
        enc2 = enc.encrypt("Hello", "aes-256-cbc", TEST_KEY32)
        assert enc1 != enc2

    def test_unsupported_cipher_raises(self):
        with pytest.raises(ValueError, match="unsupported cipher"):
            enc.encrypt("test", "UNKNOWN-CIPHER", TEST_KEY)

    def test_xor_invalid_key_raises(self):
        with pytest.raises(Exception):
            enc.encrypt("test", "xor", "not-valid-hex")

    def test_aes128gcm_short_key_raises(self):
        with pytest.raises(Exception):
            enc.encrypt("test", "aes-128-gcm", "0011")

    def test_aes256cbc_wrong_key_length_raises(self):
        with pytest.raises(Exception):
            enc.encrypt("test", "aes-256-cbc", TEST_KEY16)


class TestDecrypt:
    @pytest.mark.parametrize("cipher,key", [
        ("caesar", TEST_KEY),
        ("xor", TEST_KEY),
        ("vigenere", TEST_KEY),
        ("aes-128-gcm", TEST_KEY16),
        ("aes-256-cbc", TEST_KEY32),
    ])
    def test_round_trip(self, cipher, key):
        plaintext = "Hello, World!"
        ct = enc.encrypt(plaintext, cipher, key)
        recovered = enc.decrypt(ct, cipher, key)
        assert recovered == plaintext

    def test_unsupported_cipher_raises(self):
        with pytest.raises(ValueError, match="unsupported cipher"):
            enc.decrypt("test", "UNKNOWN-CIPHER", "")

    def test_xor_invalid_key_raises(self):
        with pytest.raises(Exception):
            enc.decrypt("48656c6c6f", "xor", "not-valid-hex")

    def test_aes128gcm_tampered_ciphertext_raises(self):
        ct = enc.encrypt("Hello", "aes-128-gcm", TEST_KEY16)
        last = "0" if ct[-1] != "0" else "f"
        tampered = ct[:-1] + last
        with pytest.raises(Exception):
            enc.decrypt(tampered, "aes-128-gcm", TEST_KEY16)

    def test_aes256cbc_invalid_hex_raises(self):
        with pytest.raises(Exception):
            enc.decrypt("not-valid-hex!!!", "aes-256-cbc", TEST_KEY32)


class TestGetCipherInfo:
    def test_caesar_returns_shift(self):
        info = enc.get_cipher_info("caesar", TEST_KEY)
        assert info.cipher == "caesar"
        assert info.key
        assert info.encoding == "plaintext"
        assert info.hint

    def test_vigenere_returns_lowercase_keyword(self):
        info = enc.get_cipher_info("vigenere", TEST_KEY)
        assert info.cipher == "vigenere"
        assert info.key == info.key.lower()
        assert info.encoding == "plaintext"

    def test_xor_returns_full_key_hex(self):
        info = enc.get_cipher_info("xor", TEST_KEY)
        assert info.cipher == "xor"
        assert info.key == TEST_KEY
        assert info.encoding == "hex"

    def test_aes128gcm_returns_first_16_bytes(self):
        info = enc.get_cipher_info("aes-128-gcm", TEST_KEY16)
        assert info.cipher == "aes-128-gcm"
        assert info.key == TEST_KEY16[:32]
        assert info.encoding == "hex"
        assert info.hint

    def test_aes256cbc_returns_full_key(self):
        info = enc.get_cipher_info("aes-256-cbc", TEST_KEY32)
        assert info.cipher == "aes-256-cbc"
        assert info.key == TEST_KEY32
        assert info.encoding == "hex"
        assert info.hint

    def test_unsupported_cipher_raises(self):
        with pytest.raises(ValueError, match="unsupported cipher"):
            enc.get_cipher_info("base64", TEST_KEY)
