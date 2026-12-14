import unittest

from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    compact_to_target,
    hash256_hex,
    merkle_root,
    target_to_compact,
    validate_target,
)


class ConsensusV2Tests(unittest.TestCase):
    def test_sha256d_known_value(self):
        self.assertEqual(
            hash256_hex(b""),
            "5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456",
        )

    def test_testnet_target_round_trip(self):
        target = compact_to_target(TEST_POW_LIMIT_BITS)
        self.assertEqual(target_to_compact(target), TEST_POW_LIMIT_BITS)
        self.assertEqual(
            validate_target(TEST_POW_LIMIT_BITS, TEST_POW_LIMIT_BITS),
            target,
        )

    def test_reject_target_above_network_limit(self):
        with self.assertRaises(ValueError):
            validate_target(0x207FFFFF, 0x1F00FFFF)

    def test_reject_negative_and_zero_targets(self):
        with self.assertRaises(ValueError):
            compact_to_target(0x20800001)
        with self.assertRaises(ValueError):
            compact_to_target(0x20000000)

    def test_header_is_80_bytes(self):
        header = BlockHeader(
            version=1,
            previous_hash="00" * 32,
            merkle_root_hash="11" * 32,
            timestamp=1,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertEqual(len(header.serialize()), 80)
        self.assertEqual(len(header.hash_bytes()), 32)

    def test_header_rejects_invalid_hash(self):
        with self.assertRaises(ValueError):
            BlockHeader(1, "xyz", "11" * 32, 1, TEST_POW_LIMIT_BITS)

    def test_merkle_root_is_deterministic(self):
        txids = ["01" * 32, "02" * 32, "03" * 32]
        self.assertEqual(merkle_root(txids), merkle_root(txids))
        self.assertEqual(len(merkle_root(txids)), 64)

    def test_empty_merkle_root(self):
        self.assertEqual(merkle_root([]), hash256_hex(b""))


    def test_mine_finds_valid_nonce(self):
        header = BlockHeader(
            version=1,
            previous_hash="00" * 32,
            merkle_root_hash="11" * 32,
            timestamp=1,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertTrue(header.mine(TEST_POW_LIMIT_BITS, max_nonce=100))
        self.assertTrue(header.check_pow(TEST_POW_LIMIT_BITS))


if __name__ == "__main__":
    unittest.main()
