import logging
import secrets
from datetime import datetime, timezone

from app.domain.candidate import Candidate
from app.domain.milestone import Milestone
from app.domain.score import GuessResult, ScoreBreakdown, SessionStats
from app.domain.session import ChaosProfile, Session, generate_random_seed, new_session
from app.domain.trait import TraitAnswer, TraitType
from app.exceptions import (
    EnumValueRequired,
    InvalidGuess,
    InvalidQuestionID,
    InsufficientQuestions,
    NoGuessesRemaining,
    NoPendingDecryption,
    NotStage2,
    PendingDecryption,
    SessionCompleted,
    SessionLocked,
    SessionNotFound,
    TeamNotFound,
    TooManySessions,
    TraitNotFound,
    TransientError,
    WrongDecryption,
    WrongWitnessKey,
)
from app.services import board as board_svc
from app.services import encryption as enc_svc
from app.services import scoring as score_svc
from app.services.catalog import CharacterCatalog, TraitCatalog
from app.services.chaos import ChaosError, ChaosService
from app.services.milestones import MilestoneService
from app.store.redis import RedisStore, TeamData, session_lock

logger = logging.getLogger(__name__)


class SessionService:
    def __init__(
        self,
        store: RedisStore,
        trait_catalog: TraitCatalog,
        character_catalog: CharacterCatalog,
        chaos_service: ChaosService,
        milestone_service: MilestoneService,
        chaos_interval: int,
        chaos_window: int,
    ) -> None:
        self._store = store
        self._traits = trait_catalog
        self._characters = character_catalog
        self._chaos = chaos_service
        self._milestones = milestone_service
        self._chaos_interval = chaos_interval
        self._chaos_window = chaos_window

    async def start_session(self, team_id: str) -> Session:
        count = await self._store.count_active_sessions(team_id)
        if count >= 2:
            raise TooManySessions()

        if not await self._store.team_exists(team_id):
            raise TeamNotFound()

        session_id = f"s_{__import__('uuid').uuid4().hex[:8]}"
        seed = generate_random_seed()

        chaos_profile = ChaosProfile(
            mode="scheduled",
            window_seconds=self._chaos_window,
            interval_seconds=self._chaos_interval,
        )

        team_data = await self._store.read_team_data(team_id) or TeamData()
        stage = 2 if team_data.solves >= 48 else 1

        session = new_session(session_id, team_id, 3, seed, chaos_profile, stage)
        session.team_solves_at_start = team_data.solves

        all_candidates = self._characters.get_all_characters()
        shuffled = board_svc.generate_board(seed, all_candidates)

        solved_set = set(team_data.solved_characters)
        available = [c for c in shuffled if c.candidate_id not in solved_set]
        reset_occurred = not available
        if reset_occurred:
            available = shuffled

        session.candidates = available
        session.board_size = len(available)

        # Build fake ID mapping
        candidate_id_map: dict[str, str] = {}
        candidate_id_map_rev: dict[str, str] = {}
        for i, c in enumerate(available):
            fake_id = f"P{i + 1:02d}"
            candidate_id_map[fake_id] = c.candidate_id
            candidate_id_map_rev[c.candidate_id] = fake_id
        session.candidate_id_map = candidate_id_map
        session.candidate_id_map_rev = candidate_id_map_rev

        # Build per-candidate trait subsets
        all_traits = self._traits.get_all_traits()
        all_trait_keys = [t.trait_key for t in all_traits]
        session.candidate_trait_subsets = board_svc.build_trait_subsets(available, all_trait_keys, seed)

        target = board_svc.select_target(available, seed)
        if target is None:
            raise RuntimeError("failed to select target candidate")
        session.target_candidate = target

        await self._store.write_session(session)
        await self._store.add_active_session(team_id, session_id)

        if reset_occurred:
            await self._store.clear_solved_characters(team_id)

        await self._store.set_active_session(team_id, session_id)

        try:
            await self._store.publish_game_update(team_id, "")
        except Exception as exc:
            logger.error("failed to publish game update on session start: %s", exc)

        await self._milestones.award_if_absent(team_id, Milestone.M1)

        logger.info("session started: %s board=%d target=%s", session_id, len(available), target.candidate_id)
        return session

    async def get_session(self, session_id: str) -> Session:
        session = await self._store.read_session(session_id)
        if session is None:
            raise SessionNotFound()
        return session

    async def ask_question(self, session_id: str, question_id: str, value: str) -> TraitAnswer:
        try:
            async with session_lock(self._store, session_id):
                return await self._ask_question_locked(session_id, question_id, value)
        except RuntimeError as exc:
            if "contention" in str(exc):
                raise SessionLocked() from exc
            raise

    async def _ask_question_locked(self, session_id: str, question_id: str, value: str) -> TraitAnswer:
        session = await self._store.read_session(session_id)
        if session is None:
            raise SessionNotFound()
        if session.completed:
            raise SessionCompleted()

        trait_def = self._traits.get_trait_by_id(question_id)
        if trait_def is None:
            raise InvalidQuestionID()

        if trait_def.type == TraitType.ENUM and not value:
            raise EnumValueRequired()

        if self._chaos.should_fail(session):
            session.increment_failure("failed")
            await self._store.write_session(session)
            raise self._chaos.get_chaos_error()

        if session.target_candidate is None:
            raise TraitNotFound()

        raw_answer, exists = session.target_candidate.get_trait(trait_def.trait_key)
        if not exists:
            raise TraitNotFound()

        if trait_def.type == TraitType.BOOLEAN:
            bool_answer = bool(raw_answer)
        else:
            bool_answer = str(raw_answer).lower() == value.lower()

        # Blocking (Stage 1 only, >=10 team solves)
        if session.stage != 2 and session.team_solves_at_start >= 10:
            if session.blocked_questions is None:
                session.blocked_questions = {}
            if question_id not in session.blocked_questions:
                blocked = secrets.token_bytes(1)[0] < 64  # ~25%
                session.blocked_questions[question_id] = blocked
            if session.blocked_questions.get(question_id, False):
                await self._store.write_session(session)
                return TraitAnswer(
                    question_id=question_id,
                    trait_key=trait_def.trait_key,
                    blocked=True,
                    message="This trait is classified. You are not permitted to know this value.",
                )

        # Encryption decision (cached per question)
        if question_id in session.encrypted_questions:
            should_encrypt = session.encrypted_questions[question_id]
        else:
            should_encrypt = False
            if session.team_solves_at_start >= 10:
                should_encrypt = secrets.token_bytes(1)[0] < 102  # ~40%
            answer_str = str(bool_answer).lower()
            session.record_question(question_id, trait_def.trait_key, answer_str, should_encrypt)

        # Build response before persisting
        if should_encrypt:
            try:
                ciphertext = enc_svc.encrypt(str(bool_answer), session.encrypt_cipher, session.encrypt_key)
            except Exception as exc:
                raise TransientError() from exc
            answer = TraitAnswer(
                question_id=question_id,
                trait_key=trait_def.trait_key,
                encrypted=True,
                ciphertext=ciphertext,
                cipher_type=session.encrypt_cipher,
            )
        else:
            answer = TraitAnswer(
                question_id=question_id,
                trait_key=trait_def.trait_key,
                encrypted=False,
                answer=bool_answer,
            )

        try:
            await self._store.write_session(session)
        except Exception as exc:
            raise TransientError() from exc

        await self._milestones.award_if_absent(session.team_id, Milestone.M2)
        if session.get_questions_asked_count() >= 3:
            await self._milestones.award_if_absent(session.team_id, Milestone.M3)
        if self._chaos.is_in_chaos_window(session):
            await self._milestones.award_if_absent(session.team_id, Milestone.S3)

        return answer

    async def submit_guess(self, session_id: str, candidate_id: str) -> GuessResult:
        try:
            async with session_lock(self._store, session_id):
                return await self._submit_guess_locked(session_id, candidate_id)
        except RuntimeError as exc:
            if "contention" in str(exc):
                raise SessionLocked() from exc
            raise

    async def _submit_guess_locked(self, session_id: str, candidate_id: str) -> GuessResult:
        session = await self._store.read_session(session_id)
        if session is None:
            raise SessionNotFound()
        if session.completed:
            raise SessionCompleted()
        if session.pending_decryption:
            raise PendingDecryption()

        if self._chaos.should_fail(session):
            session.increment_failure("failed")
            await self._store.write_session(session)
            raise self._chaos.get_chaos_error()

        if session.guesses_remaining <= 0:
            raise NoGuessesRemaining()

        # Resolve fake ID → real ID
        real_id = session.candidate_id_map.get(candidate_id)
        if real_id is None:
            # Backward compatibility: check raw real ID
            real_id = next(
                (c.candidate_id for c in session.candidates if c.candidate_id == candidate_id),
                None,
            )
        if real_id is None:
            raise InvalidGuess()

        correct = session.target_candidate is not None and session.target_candidate.candidate_id == real_id

        if correct:
            breakdown = score_svc.calculate_score(session)
            total = max(0, breakdown.base + breakdown.time_bonus + breakdown.question_bonus - breakdown.reliability_penalty)
        else:
            breakdown = ScoreBreakdown(reliability_penalty=200)
            total = -200

        session.record_guess(real_id)

        # Stage 2: 50% encrypted guess response
        if session.stage == 2 and secrets.token_bytes(1)[0] < 128:
            try:
                witness_key = enc_svc.derive_witness_key(session.session_id, session.unencrypted_trait_answers)
                encrypted_id = enc_svc.encrypt(candidate_id, session.encrypt_cipher, witness_key)
                session.pending_decryption = True
                session.pending_guess_correct = correct
                session.pending_decryption_plaintext = candidate_id
                session.pending_encrypted_response = encrypted_id
                if correct:
                    session.pending_score = total
                await self._store.write_session(session)
                return GuessResult(correct=False)
            except Exception as exc:
                logger.error("Stage 2 encrypted guess failed: %s", exc)

        if correct:
            session.correct_guess = True
            session.mark_complete(True)
        else:
            await self._store.increment_team_score(session.team_id, -200)
            session.decrement_guess()

        if not session.completed and (session.guesses_remaining <= 0 or session.get_guessed_count() >= len(session.candidates)):
            session.mark_complete(False)

        await self._store.write_session(session)

        if session.completed:
            final_score = total if correct else 0
            await self._update_team_stats(session, final_score, correct, real_id)

        if correct:
            await self._milestones.award_if_absent(session.team_id, Milestone.M4)
            if any(session.encrypted_questions.values()):
                await self._milestones.award_if_absent(session.team_id, Milestone.M5)
            if session.get_questions_asked_count() <= 10:
                await self._milestones.award_if_absent(session.team_id, Milestone.S1)

        if session.completed and session.correct_guess:
            team_data = await self._store.read_team_data(session.team_id)
            if team_data and team_data.solves >= 3:
                await self._milestones.award_if_absent(session.team_id, Milestone.S2)

        try:
            char_id = real_id if correct else ""
            await self._store.publish_game_update(session.team_id, char_id)
        except Exception as exc:
            logger.error("failed to publish game update: %s", exc)

        stats = SessionStats(
            time_seconds=session.get_elapsed_seconds(),
            questions_asked=session.get_questions_asked_count(),
            failed_requests=session.failed_requests,
        )
        return GuessResult(correct=correct, score=total, breakdown=breakdown, stats=stats)

    async def reveal(self, session_id: str) -> dict:
        try:
            async with session_lock(self._store, session_id):
                return await self._reveal_locked(session_id)
        except RuntimeError as exc:
            if "contention" in str(exc):
                raise SessionLocked() from exc
            raise

    async def _reveal_locked(self, session_id: str) -> dict:
        session = await self._store.read_session(session_id)
        if session is None:
            raise SessionNotFound()

        if self._chaos.should_fail(session):
            session.increment_failure("failed")
            await self._store.write_session(session)
            raise self._chaos.get_chaos_error()

        already_completed = session.completed

        if not already_completed and session.get_questions_asked_count() < 5:
            raise InsufficientQuestions()

        if not already_completed:
            await self._store.increment_team_score(session.team_id, -500)
            session.mark_complete(session.correct_guess)
            await self._store.write_session(session)
            await self._store.clear_active_session(session.team_id)
            await self._store.remove_active_session(session.team_id, session.session_id)

        target = session.target_candidate
        if target is None:
            raise TraitNotFound()

        fake_id = session.candidate_id_map_rev.get(target.candidate_id, target.candidate_id)
        return {
            "target": {
                "candidateId": fake_id,
                "traits": target.traits,
            },
            "stats": {
                "timeSeconds": session.get_elapsed_seconds(),
                "questionsAsked": session.get_questions_asked_count(),
                "failedRequests": session.failed_requests,
            },
            "sessionEnded": session.completed,
        }

    async def submit_decryption(
        self,
        session_id: str,
        team_id: str,
        submitted_candidate_id: str,
        witness_key: str,
    ) -> GuessResult:
        try:
            async with session_lock(self._store, session_id):
                return await self._submit_decryption_locked(session_id, team_id, submitted_candidate_id, witness_key)
        except RuntimeError as exc:
            if "contention" in str(exc):
                raise SessionLocked() from exc
            raise

    async def _submit_decryption_locked(
        self,
        session_id: str,
        team_id: str,
        submitted_candidate_id: str,
        witness_key: str,
    ) -> GuessResult:
        session = await self._store.read_session(session_id)
        if session is None:
            raise SessionNotFound()

        if session.team_id != team_id:
            raise SessionNotFound()

        if session.stage != 2:
            raise NotStage2()

        if not session.pending_decryption:
            raise NoPendingDecryption()

        if submitted_candidate_id != session.pending_decryption_plaintext:
            raise WrongDecryption()

        expected_key = enc_svc.derive_witness_key(session.session_id, session.unencrypted_trait_answers)
        if witness_key != expected_key:
            raise WrongWitnessKey()

        was_correct = session.pending_guess_correct
        pending_score = session.pending_score
        session.pending_decryption = False
        session.pending_guess_correct = False
        session.pending_decryption_plaintext = ""
        session.pending_encrypted_response = ""
        session.pending_score = 0

        if was_correct:
            final_score = pending_score + 100
            await self._store.increment_team_score(team_id, final_score)
            await self._milestones.award_if_absent(team_id, Milestone.SP1)
            if any(session.encrypted_questions.values()):
                await self._milestones.award_if_absent(team_id, Milestone.M5)
            session.mark_complete(True)
            await self._store.write_session(session)
            if session.target_candidate:
                await self._update_team_stats(session, final_score, True, session.target_candidate.candidate_id)
            stats = SessionStats(
                time_seconds=session.get_elapsed_seconds(),
                questions_asked=session.get_questions_asked_count(),
            )
            return GuessResult(correct=True, score=final_score, stats=stats)

        await self._store.increment_team_score(team_id, -200)
        session.decrement_guess()

        if session.guesses_remaining <= 0:
            session.mark_complete(False)
            await self._store.write_session(session)
            await self._update_team_stats(session, 0, False, "")
        else:
            await self._store.write_session(session)

        stats = SessionStats(
            time_seconds=session.get_elapsed_seconds(),
            questions_asked=session.get_questions_asked_count(),
        )
        return GuessResult(correct=False, stats=stats)

    async def _update_team_stats(
        self, session: Session, score: int, correct: bool, solved_char_id: str
    ) -> None:
        if correct and solved_char_id:
            try:
                await self._store.update_team_stats_atomic(session.team_id, solved_char_id, score)
                now = datetime.now(timezone.utc)
                created = session.created_at
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                elapsed_ns = int((now - created).total_seconds() * 1_000_000_000)
                await self._store.update_fastest_solve(session.team_id, elapsed_ns)
            except Exception as exc:
                logger.error("failed to update team stats: %s", exc)

        try:
            await self._store.clear_active_session(session.team_id)
            await self._store.remove_active_session(session.team_id, session.session_id)
        except Exception as exc:
            logger.error("failed to clear active session: %s", exc)
