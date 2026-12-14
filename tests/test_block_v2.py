import unittest

from src.block_v2 import BlockV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.transaction_v2 import TransactionV2, TxInput, TxOutput, OutPoint
from src.utxo_v2 import UTXOSet


OLD_TXID = "a" * 64
OWNER_KEY = "aa"
OWNER_ADDRESS = "owner-address"


class BlockV2Tests(unittest.TestCase):
    def make_block(self):
        txids = ["12" * 32]
        header = BlockHeader(
            version=1,
            previous_hash="00" * 32,
            merkle_root_hash=merkle_root(txids),
            timestamp=100,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertTrue(
            header.mine(TEST_POW_LIMIT_BITS, max_nonce=100)
        )
        return BlockV2(height=0, header=header, txids=txids)

    def make_tx(self, outpoint, pubkey, signature, amount, recipient):
        return TransactionV2(
            inputs=[
                TxInput(
                    outpoint,
                    public_key_hex=pubkey,
                    signature_hex=signature,
                )
            ],
            outputs=[TxOutput(amount, recipient)],
        )

    def make_transaction_block(self, transactions):
        txids = [tx.txid() for tx in transactions]
        header = BlockHeader(
            version=1,
            previous_hash="00" * 32,
            merkle_root_hash=merkle_root(txids),
            timestamp=100,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertTrue(
            header.mine(TEST_POW_LIMIT_BITS, max_nonce=100)
        )
        return BlockV2(
            height=0,
            header=header,
            txids=txids,
            transactions=tuple(transactions),
        )

    def test_valid_block(self):
        block = self.make_block()
        self.assertTrue(
            block.validate(
                TEST_POW_LIMIT_BITS,
                expected_height=0,
                max_timestamp=200,
            )
        )

    def test_reject_wrong_height(self):
        block = self.make_block()
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS, expected_height=1)

    def test_reject_wrong_previous_hash(self):
        block = self.make_block()
        with self.assertRaises(ValueError):
            block.validate(
                TEST_POW_LIMIT_BITS,
                expected_previous_hash="11" * 32,
            )

    def test_reject_wrong_merkle_root(self):
        block = self.make_block()
        block.txids = ["34" * 32]
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_future_timestamp(self):
        block = self.make_block()
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS, max_timestamp=50)

    def test_reject_invalid_height(self):
        block = self.make_block()
        block.height = -1
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_txid_not_matching_transaction(self):
        tx = self.make_tx(
            OutPoint(OLD_TXID, 0), OWNER_KEY, "bb", 70, "recipient"
        )
        block = self.make_transaction_block([tx])
        block.txids = ["34" * 32]

        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_duplicate_transactions(self):
        tx = self.make_tx(
            OutPoint(OLD_TXID, 0), OWNER_KEY, "bb", 70, "recipient"
        )
        block = self.make_transaction_block([tx, tx])

        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_txids_only_block_cannot_change_utxo(self):
        utxos = UTXOSet(max_money=1000)
        outpoint = OutPoint(OLD_TXID, 0)
        utxos.add_genesis_output(outpoint, 100, OWNER_ADDRESS)
        before = utxos.get(outpoint)

        block = self.make_block()

        with self.assertRaises(ValueError):
            block.validate_and_apply(
                utxos,
                pow_limit_bits=TEST_POW_LIMIT_BITS,
                signature_verifier=lambda *args: True,
                address_from_public_key=lambda key: OWNER_ADDRESS,
            )

        self.assertEqual(utxos.get(outpoint), before)

    def test_failed_second_transaction_rolls_back_block(self):
        utxos = UTXOSet(max_money=1000)
        genesis_outpoint = OutPoint(OLD_TXID, 0)
        utxos.add_genesis_output(
            genesis_outpoint, 100, OWNER_ADDRESS
        )
        before = utxos.get(genesis_outpoint)

        first = self.make_tx(
            genesis_outpoint, "aa", "bb", 70, "middle-address"
        )
        second = self.make_tx(
            OutPoint(first.txid(), 0),
            "cc",
            "cc",
            60,
            "final-address",
        )
        block = self.make_transaction_block([first, second])

        def verify(pubkey, signature, digest):
            return (
                (pubkey == "aa" and signature == "bb")
                or (pubkey == "cc" and signature == "dd")
            ) and len(digest) == 64

        def address_lookup(pubkey):
            return {
                "aa": OWNER_ADDRESS,
                "cc": "middle-address",
            }.get(pubkey, "unknown-address")

        with self.assertRaises(ValueError):
            block.validate_and_apply(
                utxos,
                pow_limit_bits=TEST_POW_LIMIT_BITS,
                signature_verifier=verify,
                address_from_public_key=address_lookup,
            )

        self.assertEqual(utxos.get(genesis_outpoint), before)
        self.assertIsNone(utxos.get(OutPoint(first.txid(), 0)))


if __name__ == "__main__":
    unittest.main()
