import unittest

from src.transaction_v2 import (
    OutPoint,
    TxInput,
    TxOutput,
    TransactionV2,
)


TXID = "a" * 64


def sample_transaction():
    return TransactionV2(
        inputs=[TxInput(OutPoint(TXID, 0))],
        outputs=[TxOutput(1000, "XYRA_test_receiver")],
    )


class TransactionV2Tests(unittest.TestCase):
    def test_valid_transaction_structure(self):
        sample_transaction().validate_structure()

    def test_txid_is_deterministic(self):
        tx = sample_transaction()
        self.assertEqual(tx.txid(), tx.txid())

    def test_serialization_is_deterministic(self):
        tx = sample_transaction()
        self.assertEqual(tx.serialize(), tx.serialize())

    def test_signing_payload_excludes_signature(self):
        tx = sample_transaction()
        before = tx.signing_payload()
        tx.inputs[0].signature_hex = "aabb"
        self.assertEqual(before, tx.signing_payload())
        self.assertNotEqual(tx.txid(), TransactionV2(
            inputs=[TxInput(
                OutPoint(TXID, 0),
                signature_hex="ccdd",
            )],
            outputs=[TxOutput(1000, "XYRA_test_receiver")],
        ).txid())

    def test_reject_invalid_txid(self):
        tx = TransactionV2(
            inputs=[TxInput(OutPoint("invalid", 0))],
            outputs=[TxOutput(1, "receiver")],
        )
        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_negative_output_index(self):
        tx = TransactionV2(
            inputs=[TxInput(OutPoint(TXID, -1))],
            outputs=[TxOutput(1, "receiver")],
        )
        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_zero_or_negative_amount(self):
        for amount in (0, -1):
            with self.subTest(amount=amount):
                tx = TransactionV2(
                    inputs=[TxInput(OutPoint(TXID, 0))],
                    outputs=[TxOutput(amount, "receiver")],
                )
                with self.assertRaises(ValueError):
                    tx.validate_structure()

    def test_reject_float_amount(self):
        tx = TransactionV2(
            inputs=[TxInput(OutPoint(TXID, 0))],
            outputs=[TxOutput(1.5, "receiver")],
        )
        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_duplicate_outpoints(self):
        tx = TransactionV2(
            inputs=[
                TxInput(OutPoint(TXID, 0)),
                TxInput(OutPoint(TXID, 0)),
            ],
            outputs=[TxOutput(1000, "receiver")],
        )
        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_empty_inputs_or_outputs(self):
        cases = [
            TransactionV2([], [TxOutput(1, "receiver")]),
            TransactionV2([TxInput(OutPoint(TXID, 0))], []),
        ]
        for tx in cases:
            with self.subTest(tx=tx):
                with self.assertRaises(ValueError):
                    tx.validate_structure()

    def test_reject_oversized_public_key(self):
        tx = sample_transaction()
        tx.inputs[0].public_key_hex = "aa" * 65

        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_oversized_signature(self):
        tx = sample_transaction()
        tx.inputs[0].signature_hex = "aa" * 73

        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_invalid_signature_hex(self):
        tx = sample_transaction()
        tx.inputs[0].signature_hex = "not-hex"
        with self.assertRaises(ValueError):
            tx.validate_structure()


if __name__ == "__main__":
    unittest.main()
