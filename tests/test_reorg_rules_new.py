import unittest

from src.consensus_v2 import (
    TEST_POW_LIMIT_BITS,
    compact_to_target,
    target_to_compact,
    merkle_root,
)
from src.difficulty_v1 import expected_bits
from src.chainwork_v2 import block_work


class TestReorgRulesNew(unittest.TestCase):
    def test_initial_difficulty_stays_fixed_before_retarget(self):
        easy = TEST_POW_LIMIT_BITS
        hard = target_to_compact(compact_to_target(easy) // 2)

        self.assertEqual(
            expected_bits(
                0, [], initial_bits=hard, pow_limit_bits=easy
            ),
            hard,
        )
        self.assertEqual(
            expected_bits(
                1, [object()], initial_bits=hard, pow_limit_bits=easy
            ),
            hard,
        )

    def test_harder_block_contributes_more_chainwork(self):
        easy = TEST_POW_LIMIT_BITS
        hard = target_to_compact(compact_to_target(easy) // 2)

        self.assertGreater(
            block_work(hard, easy),
            block_work(easy, easy),
        )

    def test_merkle_requires_list(self):
        txid = "a" * 64

        with self.assertRaises(TypeError):
            merkle_root((txid,))

        self.assertEqual(merkle_root([txid]), txid)


if __name__ == "__main__":
    unittest.main()
