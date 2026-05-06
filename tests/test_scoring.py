from datetime import datetime, timedelta, timezone

import pytest

from app.domain.session import Session
from app.services.scoring import calculate_score


def _make_session(questions: int = 1, elapsed_seconds: float = 100.0,
                  failed: int = 0, timeouts: int = 0, unhandled_5xx: int = 0) -> Session:
    return Session(
        session_id="s-test",
        team_id="t-test",
        created_at=datetime.now(timezone.utc) - timedelta(seconds=elapsed_seconds),
        questions_asked=[f"T{i:02d}" for i in range(questions)],
        failed_requests=failed,
        timeouts=timeouts,
        unhandled_5xx=unhandled_5xx,
    )


class TestCalculateScore:
    def test_base_score_is_always_1000(self):
        s = _make_session(questions=2, elapsed_seconds=5 * 60)
        breakdown = calculate_score(s)
        assert breakdown.base == 1000

    def test_time_bonus_positive_when_under_600s(self):
        s = _make_session(questions=1, elapsed_seconds=100)
        breakdown = calculate_score(s)
        assert breakdown.time_bonus > 0
        assert breakdown.time_bonus <= 600

    def test_time_bonus_zero_when_over_600s(self):
        s = _make_session(questions=1, elapsed_seconds=15 * 60)
        breakdown = calculate_score(s)
        assert breakdown.time_bonus == 0

    def test_question_bonus_three_questions(self):
        s = _make_session(questions=3, elapsed_seconds=0)
        breakdown = calculate_score(s)
        expected = 300 - (20 * 3)
        assert breakdown.question_bonus == expected

    def test_question_penalty_20_questions(self):
        s = _make_session(questions=20, elapsed_seconds=0)
        breakdown = calculate_score(s)
        # 20 questions: 300 - 20*15 = 0, then -(5*(20-15)) = -25
        assert breakdown.question_bonus == -25

    def test_question_penalty_16_questions(self):
        s = _make_session(questions=16, elapsed_seconds=0)
        breakdown = calculate_score(s)
        # 16 questions: 300 - 20*15 = 0, then -(5*(16-15)) = -5
        assert breakdown.question_bonus == -5

    def test_reliability_penalty(self):
        s = _make_session(failed=2, timeouts=1, unhandled_5xx=1)
        breakdown = calculate_score(s)
        expected = (5 * 2) + (2 * 1) + (10 * 1)
        assert breakdown.reliability_penalty == expected

    def test_total_score_is_sum_of_parts(self):
        s = _make_session(questions=2, elapsed_seconds=100, failed=1)
        breakdown = calculate_score(s)
        expected_total = breakdown.base + breakdown.time_bonus + breakdown.question_bonus - breakdown.reliability_penalty
        assert breakdown.total == expected_total
