import unittest

from src.transaction_v2 import (
    OutPoint, TxInput, TxOutput, TransactionV2
)
from src.utxo_v2 import UTXOSet


OLD_TXID = "a" * 64
OWNER_KEY = "aa"
OWNER_ADDRESS = "owner-address"


def make_tx(amount=70, signature="bb", pubkey=OWNER_KEY):
    return TransactionV2(
        inputs=[
            TxInput(
                OutPoint(OLD_TXID, 0),
                public_key_hex=pubkey,
                signature_hex=signature,
            )
        ],
        outputs=[TxOutput(amount, "recipient-address")],
    )


def setup_utxo(amount=100):
    utxos = UTXOSet(max_money=1000)
    utxos.add_genesis_output(
        OutPoint(OLD_TXID, 0), amount, OWNER_ADDRESS
    )
    return utxos


def verifier_ok(pubkey, signature, digest):
    return pubkey == OWNER_KEY and signature == "bb" and len(digest) == 64


def address_lookup(pubkey):
    return OWNER_ADDRESS if pubkey == OWNER_KEY else "other-address"


class UTXOV2Tests(unittest.TestCase):
    def test_valid_transaction_spends_and_creates_output(self):
        utxos = setup_utxo()
        tx = make_tx()
        fee = utxos.apply_transaction(
            tx,
            signature_verifier=verifier_ok,
            address_from_public_key=address_lookup,
        )
        self.assertEqual(fee, 30)
        self.assertIsNone(utxos.get(OutPoint(OLD_TXID, 0)))
        self.assertEqual(len(utxos), 1)
        self.assertEqual(utxos.get(OutPoint(tx.txid(), 0)).amount, 70)

    def test_rejects_missing_utxo(self):
        utxos = UTXOSet(max_money=1000)
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(),
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )

    def test_rejects_double_spend(self):
        utxos = setup_utxo()
        kwargs = {
            "signature_verifier": verifier_ok,
            "address_from_public_key": address_lookup,
        }
        tx = make_tx()
        utxos.apply_transaction(tx, **kwargs)
        with self.assertRaises(ValueError):
            utxos.apply_transaction(tx, **kwargs)

    def test_rejects_invalid_signature(self):
        utxos = setup_utxo()
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(signature="cc"),
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )
        self.assertIsNotNone(utxos.get(OutPoint(OLD_TXID, 0)))

    def test_rejects_wrong_owner(self):
        utxos = setup_utxo()
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(pubkey="cc"),
                signature_verifier=lambda *args: True,
                address_from_public_key=lambda key: "wrong-owner",
            )
        self.assertIsNotNone(utxos.get(OutPoint(OLD_TXID, 0)))

    def test_rejects_outputs_greater_than_inputs(self):
        utxos = setup_utxo()
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(amount=101),
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )
        self.assertIsNotNone(utxos.get(OutPoint(OLD_TXID, 0)))

    def test_rejects_missing_signature(self):
        utxos = setup_utxo()
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(signature=None),
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )

    def test_rejects_invalid_callbacks(self):
        utxos = setup_utxo()
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(),
                signature_verifier=None,
                address_from_public_key=address_lookup,
            )

    def test_rejects_invalid_genesis_output(self):
        utxos = UTXOSet(max_money=1000)
        with self.assertRaises(ValueError):
            utxos.add_genesis_output(
                OutPoint(OLD_TXID, 0), 0, OWNER_ADDRESS
            )

    def test_failed_validation_does_not_change_utxo_set(self):
        utxos = setup_utxo()
        before = len(utxos)
        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_tx(signature="cc"),
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )
        self.assertEqual(len(utxos), before)
        self.assertIsNotNone(utxos.get(OutPoint(OLD_TXID, 0)))


if __name__ == "__main__":
    unittest.main()


class UTXOV2AtomicTests(unittest.TestCase):
    def test_chained_transactions_in_batch(self):
        utxos = setup_utxo()
        first_tx = make_tx(amount=70)

        second_tx = TransactionV2(
            inputs=[
                TxInput(
                    OutPoint(first_tx.txid(), 0),
                    public_key_hex="cc",
                    signature_hex="dd",
                )
            ],
            outputs=[TxOutput(50, "recipient-address")],
        )

        def verify(pubkey, signature, digest):
            return (
                (pubkey, signature) in {("aa", "bb"), ("cc", "dd")}
                and len(digest) == 64
            )

        def address_lookup(pubkey):
            return {
                "aa": "owner-address",
                "cc": "recipient-address",
            }.get(pubkey, "unknown")

        fees = utxos.apply_transactions_atomically(
            [first_tx, second_tx],
            signature_verifier=verify,
            address_from_public_key=address_lookup,
        )

        self.assertEqual(fees, 50)
        self.assertIsNone(utxos.get(OutPoint(OLD_TXID, 0)))
        self.assertIsNone(utxos.get(OutPoint(first_tx.txid(), 0)))
        self.assertEqual(
            utxos.get(OutPoint(second_tx.txid(), 0)).amount,
            50,
        )

    def test_batch_double_spend_rolls_back(self):
        utxos = setup_utxo()
        tx = make_tx()
        original = utxos.get(OutPoint(OLD_TXID, 0))

        with self.assertRaises(ValueError):
            utxos.apply_transactions_atomically(
                [tx, tx],
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )

        self.assertEqual(len(utxos), 1)
        self.assertEqual(utxos.get(OutPoint(OLD_TXID, 0)), original)
        self.assertIsNone(utxos.get(OutPoint(tx.txid(), 0)))

    def test_invalid_later_transaction_rolls_back_batch(self):
        utxos = setup_utxo()
        first_tx = make_tx(amount=70)
        bad_tx = make_tx(amount=60, signature="cc")
        original = utxos.get(OutPoint(OLD_TXID, 0))

        with self.assertRaises(ValueError):
            utxos.apply_transactions_atomically(
                [first_tx, bad_tx],
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
            )

        self.assertEqual(len(utxos), 1)
        self.assertEqual(utxos.get(OutPoint(OLD_TXID, 0)), original)
        self.assertIsNone(utxos.get(OutPoint(first_tx.txid(), 0)))

    def test_genesis_outputs_cannot_exceed_total_cap(self):
        utxos = UTXOSet(max_money=1000)
        utxos.add_genesis_output(OutPoint("1" * 64, 0), 600, "owner-a")

        with self.assertRaises(ValueError):
            utxos.add_genesis_output(
                OutPoint("2" * 64, 0), 401, "owner-b"
            )

        self.assertEqual(len(utxos), 1)

    def test_fee_sink_failure_preserves_utxo_state(self):
        utxos = setup_utxo()
        tx = make_tx()
        original = utxos.get(OutPoint(OLD_TXID, 0))

        def failing_fee_sink(fee):
            raise RuntimeError("simulated fee callback failure")

        with self.assertRaises(RuntimeError):
            utxos.apply_transaction(
                tx,
                signature_verifier=verifier_ok,
                address_from_public_key=address_lookup,
                fee_sink=failing_fee_sink,
            )

        self.assertEqual(len(utxos), 1)
        self.assertEqual(utxos.get(OutPoint(OLD_TXID, 0)), original)
        self.assertIsNone(utxos.get(OutPoint(tx.txid(), 0)))
