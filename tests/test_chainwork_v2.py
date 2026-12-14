import unittest

from src.chainwork_v2 import block_work, cumulative_chainwork
from src.consensus_v2 import (
    MAX_TARGET,
    TEST_POW_LIMIT_BITS,
    target_to_compact,
)


class ChainworkV2Tests(unittest.TestCase):
    def test_maximum_supported_compact_target(self):
        # Target compact terbesar yang didukung format saat ini.
        bits = 0x207FFFFF
        work = block_work(bits, bits)

        self.assertGreaterEqual(work, 1)
        self.assertEqual(work, (1 << 256) // (
            (0x7FFFFF << (8 * (0x20 - 3))) + 1
        ))

    def test_harder_target_has_more_work(self):
        easy_bits = TEST_POW_LIMIT_BITS
        easy_target = 0x7FFFFF << (8 * (0x20 - 3))
        harder_target = easy_target // 2
        harder_bits = target_to_compact(harder_target)

        easy_work = block_work(easy_bits, easy_bits)
        harder_work = block_work(harder_bits, easy_bits)

        self.assertGreater(harder_work, easy_work)

    def test_cumulative_chainwork(self):
        bits = TEST_POW_LIMIT_BITS
        work = block_work(bits, bits)

        self.assertEqual(cumulative_chainwork([], bits), 0)
        self.assertEqual(cumulative_chainwork([bits], bits), work)
        self.assertEqual(
            cumulative_chainwork([bits, bits, bits], bits),
            3 * work,
        )

    def test_reject_target_above_limit(self):
        easy_bits = TEST_POW_LIMIT_BITS
        harder_target = (
            0x7FFFFF << (8 * (0x20 - 3))
        ) * 2

        if harder_target <= MAX_TARGET:
            bits = target_to_compact(harder_target)
            with self.assertRaises(ValueError):
                block_work(bits, easy_bits)


if __name__ == "__main__":
    unittest.main()
