import logging

from app.domain.milestone import Milestone, MILESTONE_SCORE_MAP

logger = logging.getLogger(__name__)


class MilestoneService:
    def __init__(self, store: "RedisStore") -> None:  # type: ignore[name-defined]
        self._store = store

    async def award_if_absent(self, team_id: str, milestone: Milestone) -> bool:
        score_bonus = MILESTONE_SCORE_MAP.get(milestone)
        if score_bonus is None:
            logger.warning("unknown milestone: %s", milestone)
            return False
        try:
            awarded = await self._store.award_milestone_atomic(team_id, milestone.value, score_bonus)
            if awarded:
                logger.info("milestone awarded: %s (+%d) for team %s", milestone.value, score_bonus, team_id)
            return awarded
        except Exception as exc:
            logger.error("failed to award milestone %s: %s", milestone.value, exc)
            return False
