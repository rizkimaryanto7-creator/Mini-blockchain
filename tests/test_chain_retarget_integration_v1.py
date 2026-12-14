import unittest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.difficulty_v1 import (
    RETARGET_INTERVAL,
    expected_bits,
)


TXIDS = ["12" * 32]


def mine_block(height, previous_hash, timestamp, bits):
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(TXIDS),
        timestamp=timestamp,
        bits=bits,
        nonce=0,
    )

    if not header.mine(bits, max_nonce=100_000):
        raise RuntimeError(
            f"Nonce valid tidak ditemukan pada height {height}"
        )

    return BlockV2(
        height=height,
        header=header,
        txids=TXIDS.copy(),
    )


class ChainRetargetIntegrationV1Tests(unittest.TestCase):
    def test_retarget_at_height_2016(self):
        chain = ChainV2()
        previous_hash = ZERO_HASH

        # Interval 60 detik membuat waktu aktual lebih cepat
        # daripada target 120 detik per blok.
        for height in range(RETARGET_INTERVAL):
            timestamp = 1000 + height * 60

            block = mine_block(
                height,
                previous_hash,
                timestamp,
                TEST_POW_LIMIT_BITS,
            )

            chain.add_block(block, max_timestamp=timestamp)
            previous_hash = block.hash_hex()

        self.assertEqual(chain.height(), 2015)

        next_height = RETARGET_INTERVAL
        next_timestamp = 1000 + next_height * 60

        required_bits = expected_bits(
            next_height,
            chain.blocks,
            initial_bits=TEST_POW_LIMIT_BITS,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
        )

        self.assertNotEqual(required_bits, TEST_POW_LIMIT_BITS)

        # Target awal masih valid secara PoW, tetapi salah
        # untuk height 2016 menurut jadwal konsensus.
        invalid = mine_block(
            next_height,
            previous_hash,
            next_timestamp,
            TEST_POW_LIMIT_BITS,
        )

        with self.assertRaisesRegex(ValueError, "Difficulty bits"):
            chain.add_block(invalid, max_timestamp=next_timestamp)

        self.assertEqual(chain.height(), 2015)
        self.assertEqual(chain.tip().hash_hex(), previous_hash)

        # Blok dengan target retarget yang benar harus diterima.
        valid = mine_block(
            next_height,
            previous_hash,
            next_timestamp,
            required_bits,
        )

        self.assertTrue(
            chain.add_block(valid, max_timestamp=next_timestamp)
        )
        self.assertEqual(chain.height(), 2016)
        self.assertEqual(chain.tip().hash_hex(), valid.hash_hex())


if __name__ == "__main__":
    unittest.main()
