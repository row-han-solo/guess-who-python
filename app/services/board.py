import random

from app.domain.candidate import Candidate


def generate_board(seed: int, all_characters: list[Candidate]) -> list[Candidate]:
    """Shuffle a copy of all characters using a seeded RNG."""
    candidates = list(all_characters)
    rng = random.Random(seed)
    rng.shuffle(candidates)
    return candidates


def select_target(candidates: list[Candidate], seed: int) -> Candidate | None:
    """Pick a deterministic target using seed+1000 offset (matches Go)."""
    if not candidates:
        return None
    rng = random.Random(seed + 1000)
    return candidates[rng.randint(0, len(candidates) - 1)]


def build_trait_subsets(
    candidates: list[Candidate],
    all_trait_keys: list[str],
    seed: int,
    subset_size: int = 20,
) -> dict[str, list[str]]:
    """
    For each candidate, shuffle the full trait key list and take the first subset_size.
    Uses a single shared RNG instance advancing across all candidates, matching Go.
    """
    size = min(subset_size, len(all_trait_keys))
    rng = random.Random(seed)
    subsets: dict[str, list[str]] = {}
    for candidate in candidates:
        shuffled = list(all_trait_keys)
        rng.shuffle(shuffled)
        subsets[candidate.candidate_id] = shuffled[:size]
    return subsets
