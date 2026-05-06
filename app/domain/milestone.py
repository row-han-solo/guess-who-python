from enum import Enum


class Milestone(str, Enum):
    M1 = "M1"
    M2 = "M2"
    M3 = "M3"
    M4 = "M4"
    M5 = "M5"
    SP1 = "SP1"
    S1 = "S1"
    S2 = "S2"
    S3 = "S3"


CORE_MILESTONE_SCORE = 1000
STRETCH_MILESTONE_SCORE = 2000
SPECIAL_MILESTONE_SCORE = 4000


class MilestoneInfo:
    def __init__(self, id: Milestone, name: str, description: str, score: int):
        self.id = id
        self.name = name
        self.description = description
        self.score = score


ALL_MILESTONES: list[MilestoneInfo] = [
    MilestoneInfo(Milestone.M1, "First Round Started", "Started your first game session", CORE_MILESTONE_SCORE),
    MilestoneInfo(Milestone.M2, "First Successful Question", "Received your first successful answer", CORE_MILESTONE_SCORE),
    MilestoneInfo(Milestone.M3, "Elimination Working", "Asked 3+ questions in a single session", CORE_MILESTONE_SCORE),
    MilestoneInfo(Milestone.M4, "First Correct Solve", "Correctly identified a character", CORE_MILESTONE_SCORE),
    MilestoneInfo(Milestone.M5, "Encrypted Answer Handled", "Successfully decoded an encrypted answer", CORE_MILESTONE_SCORE),
    MilestoneInfo(Milestone.SP1, "Cipher Master", "Correctly decrypted an encrypted guess response in Stage 2", SPECIAL_MILESTONE_SCORE),
    MilestoneInfo(Milestone.S1, "Efficiency", "Solved a character with 10 or fewer questions", STRETCH_MILESTONE_SCORE),
    MilestoneInfo(Milestone.S2, "Automation", "Achieved 3+ total correct solves", STRETCH_MILESTONE_SCORE),
    MilestoneInfo(Milestone.S3, "Resilience", "Successfully received a valid response during an active chaos window", STRETCH_MILESTONE_SCORE),
]

MILESTONE_SCORE_MAP: dict[Milestone, int] = {m.id: m.score for m in ALL_MILESTONES}
MILESTONE_META_MAP: dict[str, MilestoneInfo] = {m.id.value: m for m in ALL_MILESTONES}
