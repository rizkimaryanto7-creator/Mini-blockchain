import unittest

from src.block import Block
from src.blockchain import Blockchain


class LegacyBlockchainValidationTests(unittest.TestCase):
    def setUp(self):
        # Hindari constructor yang membuat genesis dan melakukan mining.
        self.blockchain = Blockchain.__new__(Blockchain)

    def make_valid_block(self):
        block = Block(
            index=0,
            transactions=[],
            previous_hash="00" * 32,
            difficulty=0x207FFFFF,
            timestamp=100,
        )
        block.mine()
        return block

    def test_accepts_valid_single_block_chain(self):
        block = self.make_valid_block()
        self.assertTrue(
            self.blockchain.validate_chain([block.to_dict()])
        )

    def test_rejects_modified_merkle_root(self):
        data = self.make_valid_block().to_dict()
        data["merkle_root"] = "11" * 32

        with self.assertRaises(ValueError):
            self.blockchain.validate_chain([data])

    def test_rejects_wrong_genesis_previous_hash(self):
        data = self.make_valid_block().to_dict()
        data["previous_hash"] = "11" * 32

        with self.assertRaises(ValueError):
            self.blockchain.validate_chain([data])

    def test_rejects_proof_of_work_above_target(self):
        block = Block(
            index=0,
            transactions=[],
            previous_hash="00" * 32,
            difficulty=0x03000001,
            timestamp=100,
        )

        with self.assertRaisesRegex(ValueError, "proof-of-work"):
            self.blockchain.validate_chain([block.to_dict()])


if __name__ == "__main__":
    unittest.main()
