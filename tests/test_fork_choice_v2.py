import unittest

from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    target_to_compact,
    compact_to_target,
    MAX_TARGET,
    merkle_root,
)
from src.block_v2 import BlockV2
from src.fork_choice_v2 import select_best_chain, validate_candidate


def make_block(height, parent_hash, timestamp, bits):
    txids = ["12" * 32]

    header = BlockHeader(
        version=1,
        previous_hash=parent_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=bits,
        nonce=0,
    )

    if not header.mine(bits, max_nonce=1000):
        raise RuntimeError("Nonce valid tidak ditemukan")

    return BlockV2(height=height, header=header, txids=txids)


def make_chain(timestamps, bits_list=None, initial_bits=None):
    if bits_list is None:
        bits = TEST_POW_LIMIT_BITS if initial_bits is None else initial_bits
        bits_list = [bits] * len(timestamps)

    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=initial_bits,
    )
    parent_hash = ZERO_HASH

    for height, (timestamp, bits) in enumerate(zip(timestamps, bits_list)):
        block = make_block(height, parent_hash, timestamp, bits)
        chain.add_block(block, max_timestamp=timestamp)
        parent_hash = block.hash_hex()

    return chain


class ForkChoiceV2Tests(unittest.TestCase):
    def test_selects_greater_chainwork(self):
        easy = TEST_POW_LIMIT_BITS
        easy_target = compact_to_target(easy)
        harder = target_to_compact(easy_target // 2)

        short_chain = make_chain([100])
        harder_chain = make_chain(
            [100, 101],
            [easy, easy],
        )

        selected = select_best_chain([short_chain, harder_chain])

        self.assertEqual(
            selected.chainwork(),
            harder_chain.chainwork(),
        )
        self.assertEqual(
            selected.tip().hash_hex(),
            harder_chain.tip().hash_hex(),
        )

    def test_equal_work_uses_deterministic_tie_break(self):
        chain_a = make_chain([100])
        chain_b = make_chain([101])

        selected_1 = select_best_chain([chain_a, chain_b])
        selected_2 = select_best_chain([chain_b, chain_a])

        expected_hash = min(
            chain_a.tip().hash_hex(),
            chain_b.tip().hash_hex(),
        )

        self.assertEqual(selected_1.tip().hash_hex(), expected_hash)
        self.assertEqual(
            selected_2.tip().hash_hex(),
            expected_hash,
        )

    def test_validate_candidate_preserves_initial_bits(self):
        custom_bits = target_to_compact(
            compact_to_target(TEST_POW_LIMIT_BITS) // 2
        )
        chain = make_chain([100], [custom_bits], initial_bits=custom_bits)

        checked = validate_candidate(chain)

        self.assertEqual(checked.initial_bits, custom_bits)
        self.assertEqual(checked.blocks[0].header.bits, custom_bits)

    def test_rejects_different_initial_bits(self):
        custom_bits = target_to_compact(
            compact_to_target(TEST_POW_LIMIT_BITS) // 2
        )
        chain_a = make_chain([100])
        chain_b = make_chain(
            [100],
            [custom_bits],
            initial_bits=custom_bits,
        )

        with self.assertRaisesRegex(ValueError, "parameter konsensus"):
            select_best_chain([chain_a, chain_b])

    def test_rejects_empty_candidate_list(self):
        with self.assertRaises(ValueError):
            select_best_chain([])

    def test_rejects_empty_chain(self):
        with self.assertRaises(ValueError):
            select_best_chain([ChainV2()])

    def test_rejects_invalid_candidate(self):
        chain = make_chain([100])
        chain.blocks[0].height = 7

        with self.assertRaises(ValueError):
            select_best_chain([chain])


if __name__ == "__main__":
    unittest.main()
