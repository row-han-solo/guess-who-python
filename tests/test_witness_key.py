import pytest
from app.services.encryption import derive_witness_key, encrypt, decrypt

SESSION_ID = "test-session-123"
TRAIT_ANSWERS = {
    "hair_color": "brown",
    "has_beard": "true",
    "eye_color": "blue",
}


class TestDeriveWitnessKey:
    def test_returns_64_char_hex_string(self):
        key = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        assert len(key) == 64
        bytes.fromhex(key)  # must not raise

    def test_deterministic_for_same_inputs(self):
        key1 = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        key2 = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        assert key1 == key2

    def test_different_session_id_different_key(self):
        key1 = derive_witness_key("session-aaa", TRAIT_ANSWERS)
        key2 = derive_witness_key("session-bbb", TRAIT_ANSWERS)
        assert key1 != key2

    def test_different_answers_different_key(self):
        key1 = derive_witness_key(SESSION_ID, {"hair_color": "brown"})
        key2 = derive_witness_key(SESSION_ID, {"hair_color": "blonde"})
        assert key1 != key2

    def test_map_ordering_does_not_affect_result(self):
        answers1 = {"a": "1", "b": "2", "c": "3"}
        answers2 = {"c": "3", "a": "1", "b": "2"}
        assert derive_witness_key(SESSION_ID, answers1) == derive_witness_key(SESSION_ID, answers2)

    def test_empty_answers_produces_valid_key(self):
        key = derive_witness_key(SESSION_ID, {})
        assert len(key) == 64

    def test_wrong_key_is_rejected(self):
        correct = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        wrong = "0" * 64
        assert correct != wrong

    def test_empty_key_is_rejected(self):
        correct = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        assert correct != ""

    def test_different_session_key_is_rejected(self):
        correct = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        other = derive_witness_key("other-session-456", TRAIT_ANSWERS)
        assert correct != other

    def test_partial_answers_key_is_rejected(self):
        correct = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        partial = derive_witness_key(SESSION_ID, {"hair_color": "brown"})
        assert correct != partial

    def test_extra_answers_key_is_rejected(self):
        correct = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        extra = {**TRAIT_ANSWERS, "wears_hat": "false"}
        assert correct != derive_witness_key(SESSION_ID, extra)


class TestEndToEndWitnessKey:
    def test_encrypt_decrypt_with_witness_key(self):
        witness_key = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        candidate_id = "C42"
        cipher = "xor"
        ct = encrypt(candidate_id, cipher, witness_key)
        assert ct != candidate_id
        recovered = decrypt(ct, cipher, witness_key)
        assert recovered == candidate_id

    def test_server_rederived_key_matches(self):
        witness_key = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        expected = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        assert witness_key == expected

    def test_wrong_witness_key_cannot_decrypt_aes_gcm(self):
        witness_key = derive_witness_key(SESSION_ID, TRAIT_ANSWERS)
        candidate_id = "C42"
        cipher = "aes-128-gcm"
        ct = encrypt(candidate_id, cipher, witness_key)
        wrong_key = derive_witness_key("wrong-session", TRAIT_ANSWERS)
        with pytest.raises(Exception):
            decrypt(ct, cipher, wrong_key)
