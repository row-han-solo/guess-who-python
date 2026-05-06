import pytest

from app.domain.candidate import Candidate
from app.services.board import generate_board, select_target


def _make_candidates(n: int = 64) -> list[Candidate]:
    return [
        Candidate(
            candidate_id=f"C{i+1:02d}",
            display_name=f"Character {i+1}",
            image_path=f"/images/C{i+1:02d}.png",
            traits={"T01": True},
        )
        for i in range(n)
    ]


class TestGenerateBoard:
    def test_board_contains_all_64_candidates(self):
        candidates = _make_candidates(64)
        board = generate_board(12345, candidates)
        assert len(board) == 64

    def test_candidate_ids_are_unique(self):
        candidates = _make_candidates(64)
        board = generate_board(12345, candidates)
        ids = [c.candidate_id for c in board]
        assert len(ids) == len(set(ids))

    def test_candidates_have_traits(self):
        candidates = _make_candidates(64)
        board = generate_board(12345, candidates)
        assert board[0].traits
        assert "T01" in board[0].traits

    def test_different_seeds_produce_different_orders(self):
        candidates = _make_candidates(64)
        board1 = generate_board(11111, candidates)
        board2 = generate_board(22222, candidates)
        ids1 = [c.candidate_id for c in board1]
        ids2 = [c.candidate_id for c in board2]
        different = sum(1 for a, b in zip(ids1, ids2) if a != b)
        assert different > 0

    def test_same_seed_produces_identical_order(self):
        candidates = _make_candidates(64)
        board1 = generate_board(99999, candidates)
        board2 = generate_board(99999, candidates)
        for c1, c2 in zip(board1, board2):
            assert c1.candidate_id == c2.candidate_id


class TestSelectTarget:
    def test_selects_a_candidate_from_the_board(self):
        candidates = _make_candidates(64)
        board = generate_board(12345, candidates)
        target = select_target(board, 12345)
        assert target is not None
        assert any(c.candidate_id == target.candidate_id for c in board)

    def test_returns_none_for_empty_list(self):
        target = select_target([], 12345)
        assert target is None

    def test_same_seed_always_picks_same_target(self):
        candidates = _make_candidates(64)
        board = generate_board(12345, candidates)
        t1 = select_target(board, 12345)
        t2 = select_target(board, 12345)
        assert t1 is not None
        assert t2 is not None
        assert t1.candidate_id == t2.candidate_id

    def test_different_seeds_likely_pick_different_targets(self):
        candidates = _make_candidates(64)
        board = generate_board(12345, candidates)
        targets = {select_target(board, seed).candidate_id for seed in range(20)}
        assert len(targets) > 1
