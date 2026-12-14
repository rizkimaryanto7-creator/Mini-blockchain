import unittest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    compact_to_target,
    target_to_compact,
    merkle_root,
)


def make_block(height, previous_hash, timestamp, bits=TEST_POW_LIMIT_BITS):
    txids = ["12" * 32]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=bits,
        nonce=0,
    )

    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise RuntimeError("Nonce valid tidak ditemukan")

    return BlockV2(height=height, header=header, txids=txids)


class ChainConsensusV1Tests(unittest.TestCase):
    def test_timestamp_must_exceed_median(self):
        chain = ChainV2()
        genesis = make_block(0, ZERO_HASH, 100)
        chain.add_block(genesis, max_timestamp=1000)

        invalid = make_block(1, genesis.hash_hex(), 100)
        with self.assertRaisesRegex(ValueError, "median-time-past"):
            chain.add_block(invalid, max_timestamp=1000)

        self.assertEqual(chain.height(), 0)

    def test_timestamp_may_be_below_tip_if_above_median(self):
        chain = ChainV2()

        timestamps = [100, 110, 200]
        previous_hash = ZERO_HASH

        for height, timestamp in enumerate(timestamps):
            block = make_block(height, previous_hash, timestamp)
            chain.add_block(block, max_timestamp=1000)
            previous_hash = block.hash_hex()

        # Median timestamp dari [100, 110, 200] adalah 110.
        # Timestamp 150 boleh diterima walau di bawah timestamp tip 200.
        candidate = make_block(3, previous_hash, 150)
        self.assertTrue(chain.add_block(candidate, max_timestamp=1000))
        self.assertEqual(chain.height(), 3)

    def test_reject_timestamp_above_local_limit(self):
        chain = ChainV2()
        future = make_block(0, ZERO_HASH, 300)

        with self.assertRaisesRegex(ValueError, "Timestamp"):
            chain.add_block(future, max_timestamp=200)

        self.assertEqual(chain.height(), -1)

    def test_reject_wrong_scheduled_bits_after_genesis(self):
        chain = ChainV2()
        genesis = make_block(0, ZERO_HASH, 100)
        chain.add_block(genesis, max_timestamp=1000)

        harder_bits = target_to_compact(
            compact_to_target(TEST_POW_LIMIT_BITS) // 2
        )
        txids = ["12" * 32]
        header = BlockHeader(
            version=1,
            previous_hash=genesis.hash_hex(),
            merkle_root_hash=merkle_root(txids),
            timestamp=101,
            bits=harder_bits,
            nonce=0,
        )

        if not header.mine(harder_bits, max_nonce=10000):
            self.fail("Nonce valid tidak ditemukan dalam tes")

        invalid = BlockV2(
            height=1,
            header=header,
            txids=txids,
        )

        with self.assertRaisesRegex(ValueError, "Difficulty bits"):
            chain.add_block(invalid, max_timestamp=1000)

        self.assertEqual(chain.height(), 0)
        self.assertEqual(chain.tip().hash_hex(), genesis.hash_hex())

    def test_reject_wrong_bits(self):
        chain = ChainV2()
        # TEST_POW_LIMIT_BITS tetap menjadi target awal chain ini.
        wrong_bits = 0x2070FFFF
        invalid = make_block(0, ZERO_HASH, 100, bits=wrong_bits)

        with self.assertRaisesRegex(ValueError, "Difficulty bits"):
            chain.add_block(invalid, max_timestamp=1000)

        self.assertEqual(chain.height(), -1)


if __name__ == "__main__":
    unittest.main()
