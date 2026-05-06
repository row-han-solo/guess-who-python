import os
import random
import secrets
import struct
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.domain.candidate import Candidate


class ChaosMode(str):
    SCHEDULED = "scheduled"
    PROBABILISTIC = "probabilistic"


class ChaosProfile(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    mode: str = "scheduled"
    window_seconds: int = 90
    interval_seconds: int = 240


class Session(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    session_id: str
    team_id: str
    board_size: int = 64
    traits_available: int = 64
    guess_limit: int = 3
    chaos_profile: ChaosProfile = Field(default_factory=ChaosProfile)
    candidates: list[Candidate] = Field(default_factory=list)
    target_candidate: Candidate | None = None
    # seed is never serialised to Redis (excluded from JSON)
    seed: int = Field(default=0, exclude=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    questions_asked: list[str] = Field(default_factory=list)
    failed_requests: int = 0
    timeouts: int = 0
    unhandled_5xx: int = 0
    guesses_remaining: int = 3
    completed: bool = False
    correct_guess: bool = False
    guessed_candidates: dict[str, bool] = Field(default_factory=dict)
    candidate_id_map: dict[str, str] = Field(default_factory=dict)      # fakeID -> realID
    candidate_id_map_rev: dict[str, str] = Field(default_factory=dict)  # realID -> fakeID
    encrypt_key: str = ""
    encrypt_cipher: str = ""
    encrypted_questions: dict[str, bool] = Field(default_factory=dict)
    blocked_questions: dict[str, bool] = Field(default_factory=dict)
    candidate_trait_subsets: dict[str, list[str]] = Field(default_factory=dict)
    revealed_traits: list[str] = Field(default_factory=list)
    stage: int = 1
    pending_decryption: bool = False
    pending_guess_correct: bool = False
    pending_decryption_plaintext: str = ""
    pending_score: int = 0
    pending_encrypted_response: str = ""
    unencrypted_trait_answers: dict[str, str] = Field(default_factory=dict)
    team_solves_at_start: int = 0

    def record_question(self, question_id: str, trait_key: str, answer: str, encrypted: bool) -> None:
        self.questions_asked.append(question_id)
        self.encrypted_questions[question_id] = encrypted
        self.reveal_trait(trait_key)
        if not encrypted:
            self.unencrypted_trait_answers[trait_key] = answer

    def increment_failure(self, failure_type: str) -> None:
        if failure_type == "failed":
            self.failed_requests += 1
        elif failure_type == "timeout":
            self.timeouts += 1
        elif failure_type == "5xx":
            self.unhandled_5xx += 1

    def mark_complete(self, correct: bool) -> None:
        self.completed = True
        self.correct_guess = correct

    def decrement_guess(self) -> None:
        if self.guesses_remaining > 0:
            self.guesses_remaining -= 1

    def record_guess(self, candidate_id: str) -> None:
        self.guessed_candidates[candidate_id] = True

    def has_guessed_candidate(self, candidate_id: str) -> bool:
        return self.guessed_candidates.get(candidate_id, False)

    def get_guessed_count(self) -> int:
        return len(self.guessed_candidates)

    def get_elapsed_seconds(self) -> int:
        now = datetime.now(timezone.utc)
        # Ensure created_at is timezone-aware
        created = self.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return int((now - created).total_seconds())

    def get_questions_asked_count(self) -> int:
        return len(self.questions_asked)

    def is_trait_visible_for_candidate(self, candidate_id: str, trait_name: str) -> bool:
        if not self.candidate_trait_subsets:
            return True
        subset = self.candidate_trait_subsets.get(candidate_id, [])
        if trait_name in subset:
            return True
        return trait_name in self.revealed_traits

    def reveal_trait(self, trait_name: str) -> None:
        if trait_name not in self.revealed_traits:
            self.revealed_traits.append(trait_name)

    def to_json(self) -> str:
        return self.model_dump_json(by_alias=True)

    @classmethod
    def from_json(cls, raw: str) -> "Session":
        return cls.model_validate_json(raw)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True)


def new_session(
    session_id: str,
    team_id: str,
    guess_limit: int,
    seed: int,
    chaos_profile: ChaosProfile,
    stage: int,
) -> Session:
    key_bytes = secrets.token_bytes(32)
    encrypt_key = key_bytes.hex()

    if stage == 2:
        cipher_pool = ["xor", "aes-128-gcm", "aes-256-cbc"]
    else:
        cipher_pool = ["caesar", "vigenere", "xor", "aes-128-gcm", "aes-256-cbc"]

    rng = random.Random(seed)
    encrypt_cipher = rng.choice(cipher_pool)

    return Session(
        session_id=session_id,
        team_id=team_id,
        board_size=64,
        traits_available=64,
        guess_limit=guess_limit,
        chaos_profile=chaos_profile,
        seed=seed,
        created_at=datetime.now(timezone.utc),
        guesses_remaining=guess_limit,
        encrypt_key=encrypt_key,
        encrypt_cipher=encrypt_cipher,
        stage=stage,
    )


def generate_random_seed() -> int:
    """Return a cryptographically random signed int64 seed (matches Go's binary.LittleEndian int64)."""
    b = os.urandom(8)
    return struct.unpack("<q", b)[0]
