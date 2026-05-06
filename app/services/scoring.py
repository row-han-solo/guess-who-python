from app.domain.score import ScoreBreakdown
from app.domain.session import Session


def calculate_score(session: Session) -> ScoreBreakdown:
    return ScoreBreakdown(
        base=1000,
        time_bonus=_time_bonus(session),
        question_bonus=_question_bonus(session),
        reliability_penalty=_reliability_penalty(session),
    )


def _time_bonus(session: Session) -> int:
    elapsed = session.get_elapsed_seconds()
    return max(0, 600 - elapsed)


def _question_bonus(session: Session) -> int:
    q = session.get_questions_asked_count()
    bonus = 300 - (20 * q)
    if bonus < 0:
        excess = q - 15
        return -(5 * excess) if excess > 0 else 0
    return bonus


def _reliability_penalty(session: Session) -> int:
    return (
        (5 * session.failed_requests)
        + (2 * session.timeouts)
        + (10 * session.unhandled_5xx)
    )
