from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ScoreBreakdown(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    base: int = 0
    time_bonus: int = 0
    question_bonus: int = 0
    reliability_penalty: int = 0

    @property
    def total(self) -> int:
        return self.base + self.time_bonus + self.question_bonus - self.reliability_penalty


class SessionStats(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    time_seconds: int = 0
    questions_asked: int = 0
    failed_requests: int = 0


class GuessResult(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    correct: bool
    score: int = 0
    breakdown: ScoreBreakdown = ScoreBreakdown()
    stats: SessionStats = SessionStats()


class RevealResult(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    target: dict = {}
    stats: SessionStats = SessionStats()
    session_ended: bool = False
