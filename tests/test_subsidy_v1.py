import pytest

from src.subsidy_v1 import (
    INITIAL_SUBSIDY,
    HALVING_INTERVAL,
    block_subsidy,
)


def test_genesis_has_no_subsidy():
    assert block_subsidy(0) == 0


def test_initial_subsidy_and_first_halving_boundary():
    assert block_subsidy(1) == INITIAL_SUBSIDY
    assert block_subsidy(HALVING_INTERVAL) == INITIAL_SUBSIDY
    assert block_subsidy(HALVING_INTERVAL + 1) == INITIAL_SUBSIDY // 2


def test_second_halving_boundary():
    assert block_subsidy(420_000) == INITIAL_SUBSIDY // 2
    assert block_subsidy(420_001) == INITIAL_SUBSIDY // 4


def test_subsidy_uses_integer_rounding():
    assert block_subsidy(210_000 * 32 + 1) == 1
    assert block_subsidy(210_000 * 33 + 1) == 0


@pytest.mark.parametrize("height", [-1, 1.5, True, "1", None])
def test_invalid_height_is_rejected(height):
    with pytest.raises(ValueError):
        block_subsidy(height)
