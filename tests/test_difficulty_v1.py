import unittest
from types import SimpleNamespace

from src.consensus_v2 import (
    TEST_POW_LIMIT_BITS,
    compact_to_target,
)
from src.difficulty_v1 import (
    MAX_ELAPSED,
    MIN_ELAPSED,
    RETARGET_INTERVAL,
    TARGET_TIMESPAN,
    calculate_retarget_bits,
)


def make_history(first_timestamp, elapsed, bits=TEST_POW_LIMIT_BITS):
    last_timestamp = first_timestamp + elapsed
    blocks = []

    for i in range(RETARGET_INTERVAL):
        timestamp = first_timestamp + (
            (last_timestamp - first_timestamp) * i
            // (RETARGET_INTERVAL - 1)
        )
        blocks.append(
            SimpleNamespace(
                header=SimpleNamespace(
                    bits=bits,
                    timestamp=timestamp,
                )
            )
        )

    return blocks


class DifficultyV1Tests(unittest.TestCase):
    def test_normal_retarget_keeps_target(self):
        history = make_history(1000, TARGET_TIMESPAN)

        bits = calculate_retarget_bits(
            history,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertEqual(bits, TEST_POW_LIMIT_BITS)

    def test_fast_blocks_reduce_target(self):
        history = make_history(1000, MIN_ELAPSED - 1)
        old_target = compact_to_target(TEST_POW_LIMIT_BITS)

        bits = calculate_retarget_bits(
            history,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertLessEqual(compact_to_target(bits), old_target)

    def test_slow_blocks_increase_target(self):
        history = make_history(1000, MAX_ELAPSED + 1)
        old_target = compact_to_target(TEST_POW_LIMIT_BITS)

        bits = calculate_retarget_bits(
            history,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertGreaterEqual(compact_to_target(bits), old_target)

    def test_reject_insufficient_history(self):
        with self.assertRaises(ValueError):
            calculate_retarget_bits(
                [],
                pow_limit_bits=TEST_POW_LIMIT_BITS,
            )


if __name__ == "__main__":
    unittest.main()
