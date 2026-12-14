import unittest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)


def make_block(height, previous_hash, timestamp, txids=None):
    if txids is None:
        txids = ["12" * 32]

    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )

    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100):
        raise RuntimeError("Nonce valid tidak ditemukan dalam tes")

    return BlockV2(
        height=height,
        header=header,
        txids=txids,
    )


def make_mtp_test_chain():
    chain = ChainV2()
    for height in range(11):
        previous = chain.tip()
        previous_hash = ZERO_HASH if previous is None else previous.hash_hex()
        block = make_block(height, previous_hash, 100 + height)
        chain.add_block(block, max_timestamp=1000)
    return chain


class ChainV2Tests(unittest.TestCase):
    def test_add_genesis_and_second_block(self):
        chain = ChainV2()

        genesis = make_block(0, ZERO_HASH, 100)
        self.assertTrue(chain.add_block(genesis, max_timestamp=200))
        self.assertEqual(chain.height(), 0)

        second = make_block(1, genesis.hash_hex(), 101)
        self.assertTrue(chain.add_block(second, max_timestamp=200))

        self.assertEqual(chain.height(), 1)
        self.assertEqual(chain.tip().hash_hex(), second.hash_hex())

    def test_reject_wrong_height(self):
        chain = ChainV2()
        wrong = make_block(1, ZERO_HASH, 100)

        with self.assertRaises(ValueError):
            chain.add_block(wrong, max_timestamp=200)

        self.assertEqual(chain.height(), -1)

    def test_reject_wrong_parent(self):
        chain = ChainV2()
        genesis = make_block(0, ZERO_HASH, 100)
        chain.add_block(genesis, max_timestamp=200)

        wrong = make_block(1, "11" * 32, 101)

        with self.assertRaises(ValueError):
            chain.add_block(wrong, max_timestamp=200)

        self.assertEqual(chain.height(), 0)

    def test_reject_non_increasing_timestamp(self):
        chain = ChainV2()
        genesis = make_block(0, ZERO_HASH, 100)
        chain.add_block(genesis, max_timestamp=200)

        second = make_block(1, genesis.hash_hex(), 100)

        with self.assertRaises(ValueError):
            chain.add_block(second, max_timestamp=200)

        self.assertEqual(chain.height(), 0)

    def test_reject_timestamp_too_far_ahead(self):
        chain = ChainV2()
        future = make_block(0, ZERO_HASH, 300)

        with self.assertRaises(ValueError):
            chain.add_block(future, max_timestamp=200)

        self.assertEqual(chain.height(), -1)


    def test_reject_timestamp_equal_to_median_time_past(self):
        chain = make_mtp_test_chain()
        median = chain.median_time_past()
        previous = chain.tip()

        candidate = make_block(
            previous.height + 1,
            previous.hash_hex(),
            median,
        )

        with self.assertRaisesRegex(ValueError, "median-time-past"):
            chain.add_block(candidate, max_timestamp=1000)

        self.assertEqual(chain.height(), 10)

    def test_accept_timestamp_above_median_time_past(self):
        chain = make_mtp_test_chain()
        median = chain.median_time_past()
        previous = chain.tip()

        candidate = make_block(
            previous.height + 1,
            previous.hash_hex(),
            median + 1,
        )

        self.assertTrue(chain.add_block(candidate, max_timestamp=1000))
        self.assertEqual(chain.height(), 11)


    def test_chainwork_increases_when_block_added(self):
        chain = ChainV2()

        genesis = make_block(0, ZERO_HASH, 100)
        chain.add_block(genesis, max_timestamp=200)
        first_work = chain.chainwork()

        second = make_block(1, genesis.hash_hex(), 101)
        chain.add_block(second, max_timestamp=200)

        self.assertGreater(chain.chainwork(), first_work)
        self.assertEqual(
            chain.chainwork(),
            2 * first_work,
        )


    def test_reject_invalid_pow_limit(self):
        with self.assertRaises(ValueError):
            ChainV2(pow_limit_bits=0)


if __name__ == "__main__":
    unittest.main()