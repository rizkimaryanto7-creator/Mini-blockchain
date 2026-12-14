import unittest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)


HARD_BITS = 0x1F7FFFFF
TXIDS = ["12" * 32]


def make_block(height, previous_hash, timestamp, bits):
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(TXIDS),
        timestamp=timestamp,
        bits=bits,
        nonce=0,
    )

    if not header.mine(bits, max_nonce=1000):
        raise RuntimeError("Nonce valid tidak ditemukan dalam tes")

    return BlockV2(
        height=height,
        header=header,
        txids=TXIDS,
    )


class ChainDifficultyEnforcementTests(unittest.TestCase):
    def test_reject_wrong_bits_on_second_block(self):
        chain = ChainV2()

        genesis = make_block(
            0, ZERO_HASH, 100, TEST_POW_LIMIT_BITS
        )
        chain.add_block(genesis, max_timestamp=200)

        wrong = make_block(
            1, genesis.hash_hex(), 101, HARD_BITS
        )

        with self.assertRaisesRegex(ValueError, "Difficulty bits"):
            chain.add_block(wrong, max_timestamp=200)

        # Blok yang ditolak tidak boleh mengubah rantai.
        self.assertEqual(chain.height(), 0)
        self.assertEqual(chain.tip().hash_hex(), genesis.hash_hex())


if __name__ == "__main__":
    unittest.main()
