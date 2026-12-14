import unittest
from types import SimpleNamespace

from src.consensus_v2 import (
    TEST_POW_LIMIT_BITS,
    compact_to_target,
    target_to_compact,
)
from src.difficulty_v1 import (
    RETARGET_INTERVAL,
    TARGET_TIMESPAN,
    expected_bits,
)


def make_history(elapsed, bits=TEST_POW_LIMIT_BITS):
    first_timestamp = 1000
    last_timestamp = first_timestamp + elapsed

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


class DifficultyScheduleV1Tests(unittest.TestCase):
    def test_height_2016_uses_retarget(self):
        history = make_history(TARGET_TIMESPAN // 2)

        result = expected_bits(
            RETARGET_INTERVAL,
            history,
            initial_bits=TEST_POW_LIMIT_BITS,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        old_target = compact_to_target(TEST_POW_LIMIT_BITS)
        new_target = compact_to_target(result)

        self.assertLess(new_target, old_target)

    def test_height_2015_keeps_initial_bits(self):
        history = make_history(TARGET_TIMESPAN)

        result = expected_bits(
            RETARGET_INTERVAL - 1,
            history[:RETARGET_INTERVAL - 1],
            initial_bits=TEST_POW_LIMIT_BITS,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertEqual(result, TEST_POW_LIMIT_BITS)

    def test_non_retarget_height_keeps_initial_bits(self):
        history = [
            SimpleNamespace(
                header=SimpleNamespace(
                    bits=TEST_POW_LIMIT_BITS,
                    timestamp=1000 + i * 120,
                )
            )
            for i in range(10)
        ]

        result = expected_bits(
            10,
            history,
            initial_bits=TEST_POW_LIMIT_BITS,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertEqual(result, TEST_POW_LIMIT_BITS)

    def test_retarget_rejects_insufficient_history(self):
        with self.assertRaises(ValueError):
            expected_bits(
                RETARGET_INTERVAL,
                [],
                initial_bits=TEST_POW_LIMIT_BITS,
                pow_limit_bits=TEST_POW_LIMIT_BITS,
            )

    def test_negative_height_is_rejected(self):
        with self.assertRaises(ValueError):
            expected_bits(
                -1,
                [],
                initial_bits=TEST_POW_LIMIT_BITS,
                pow_limit_bits=TEST_POW_LIMIT_BITS,
            )


if __name__ == "__main__":
    unittest.main()
