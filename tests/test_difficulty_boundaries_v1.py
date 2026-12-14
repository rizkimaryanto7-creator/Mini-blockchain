import unittest
from types import SimpleNamespace

from src.consensus_v2 import (
    TEST_POW_LIMIT_BITS,
    compact_to_target,
)
from src.difficulty_v1 import (
    MIN_ELAPSED,
    MAX_ELAPSED,
    RETARGET_INTERVAL,
    TARGET_TIMESPAN,
    calculate_retarget_bits,
    expected_bits,
)


# Target awal dibuat lebih sulit daripada batas termudah jaringan.
HARD_BITS = 0x1F7FFFFF


def make_history(elapsed, bits=HARD_BITS):
    first_timestamp = 1000
    return [
        SimpleNamespace(
            header=SimpleNamespace(
                bits=bits,
                timestamp=first_timestamp
                + elapsed * i // (RETARGET_INTERVAL - 1),
            )
        )
        for i in range(RETARGET_INTERVAL)
    ]


class DifficultyBoundaryTests(unittest.TestCase):
    def test_slow_blocks_really_increase_target(self):
        history = make_history(MAX_ELAPSED + 1)
        old_target = compact_to_target(HARD_BITS)

        result = calculate_retarget_bits(
            history,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )
        new_target = compact_to_target(result)

        self.assertGreater(new_target, old_target)
        self.assertLessEqual(
            new_target,
            compact_to_target(TEST_POW_LIMIT_BITS),
        )

    def test_fast_blocks_reduce_target(self):
        history = make_history(MIN_ELAPSED - 1)
        old_target = compact_to_target(HARD_BITS)

        result = calculate_retarget_bits(
            history,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertLess(compact_to_target(result), old_target)

    def test_minimum_elapsed_is_clamped(self):
        below_minimum = calculate_retarget_bits(
            make_history(MIN_ELAPSED - 1),
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )
        at_minimum = calculate_retarget_bits(
            make_history(MIN_ELAPSED),
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertEqual(below_minimum, at_minimum)

    def test_maximum_elapsed_is_clamped(self):
        above_maximum = calculate_retarget_bits(
            make_history(MAX_ELAPSED + 1),
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )
        at_maximum = calculate_retarget_bits(
            make_history(MAX_ELAPSED),
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertEqual(above_maximum, at_maximum)

    def test_non_boundary_height_uses_previous_block_bits(self):
        height = RETARGET_INTERVAL + 1

        history = [
            SimpleNamespace(
                header=SimpleNamespace(
                    bits=HARD_BITS if i == RETARGET_INTERVAL else TEST_POW_LIMIT_BITS,
                    timestamp=1000 + i * 120,
                )
            )
            for i in range(height)
        ]

        result = expected_bits(
            height,
            history,
            initial_bits=TEST_POW_LIMIT_BITS,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertEqual(result, HARD_BITS)


if __name__ == "__main__":
    unittest.main()
