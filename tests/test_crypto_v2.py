import unittest

from src.crypto_v2 import (
    address_from_public_key,
    public_key_from_private_key,
    sign_transaction_v2,
    signing_digest,
    verify_transaction_input_v2,
)
from src.transaction_v2 import (
    OutPoint,
    TransactionV2,
    TxInput,
    TxOutput,
)
from src.wallet import Wallet


NETWORK = "kopi-mainnet-1"
KEY_A = "01" * 32
KEY_B = "02" * 32


def make_unsigned_tx():
    return TransactionV2(
        inputs=[
            TxInput(OutPoint("a" * 64, 0)),
            TxInput(OutPoint("b" * 64, 1)),
        ],
        outputs=[
            TxOutput(120, "recipient-one"),
            TxOutput(70, "recipient-two"),
        ],
    )


def make_signed_tx():
    addresses = [
        address_from_public_key(public_key_from_private_key(KEY_A)),
        address_from_public_key(public_key_from_private_key(KEY_B)),
    ]
    tx = make_unsigned_tx()
    signed = sign_transaction_v2(
        tx,
        NETWORK,
        [(150, addresses[0]), (60, addresses[1])],
        [KEY_A, KEY_B],
    )
    return tx, signed, addresses


class CryptoV2Tests(unittest.TestCase):
    def test_address_matches_legacy_wallet(self):
        wallet = Wallet(private_key_hex=KEY_A)
        pubkey = public_key_from_private_key(KEY_A)
        self.assertEqual(pubkey, wallet.public_key_hex)
        self.assertEqual(address_from_public_key(pubkey), wallet.address)

    def test_signatures_verify_for_all_inputs(self):
        _, tx, addresses = make_signed_tx()
        self.assertTrue(
            verify_transaction_input_v2(tx, NETWORK, 0, 150, addresses[0])
        )
        self.assertTrue(
            verify_transaction_input_v2(tx, NETWORK, 1, 60, addresses[1])
        )

    def test_signing_does_not_mutate_original(self):
        original, signed, _ = make_signed_tx()
        self.assertIsNone(original.inputs[0].public_key_hex)
        self.assertIsNone(original.inputs[0].signature_hex)
        self.assertIsNotNone(signed.inputs[0].signature_hex)

    def test_rejects_wrong_network(self):
        _, tx, addresses = make_signed_tx()
        self.assertFalse(
            verify_transaction_input_v2(
                tx, "kopi-testnet-1", 0, 150, addresses[0]
            )
        )

    def test_rejects_wrong_input_index(self):
        _, tx, addresses = make_signed_tx()
        self.assertFalse(
            verify_transaction_input_v2(tx, NETWORK, 0, 60, addresses[0])
        )

    def test_rejects_wrong_prevout_amount(self):
        _, tx, addresses = make_signed_tx()
        self.assertFalse(
            verify_transaction_input_v2(tx, NETWORK, 0, 149, addresses[0])
        )

    def test_rejects_wrong_owner(self):
        _, tx, addresses = make_signed_tx()
        self.assertFalse(
            verify_transaction_input_v2(
                tx, NETWORK, 0, 150, addresses[1]
            )
        )

    def test_rejects_modified_output(self):
        _, tx, addresses = make_signed_tx()
        tx.outputs[0] = TxOutput(119, "recipient-one")
        self.assertFalse(
            verify_transaction_input_v2(tx, NETWORK, 0, 150, addresses[0])
        )

    def test_rejects_modified_signature(self):
        _, tx, addresses = make_signed_tx()
        tx.inputs[0].signature_hex = "00" * 10
        self.assertFalse(
            verify_transaction_input_v2(tx, NETWORK, 0, 150, addresses[0])
        )

    def test_digest_changes_with_network(self):
        _, tx, addresses = make_signed_tx()
        main = signing_digest(tx, "kopi-mainnet-1", 0, 150, addresses[0])
        test = signing_digest(tx, "kopi-testnet-1", 0, 150, addresses[0])
        self.assertNotEqual(main, test)

    def test_digest_changes_with_input_index(self):
        _, tx, addresses = make_signed_tx()
        first = signing_digest(tx, NETWORK, 0, 150, addresses[0])
        second = signing_digest(tx, NETWORK, 1, 60, addresses[1])
        self.assertNotEqual(first, second)

    def test_rejects_unknown_network(self):
        _, tx, addresses = make_signed_tx()
        with self.assertRaises(ValueError):
            signing_digest(tx, "unknown-network", 0, 150, addresses[0])

    def test_rejects_wrong_private_key_owner(self):
        tx = TransactionV2(
            inputs=[TxInput(OutPoint("c" * 64, 0))],
            outputs=[TxOutput(10, "recipient")],
        )
        address_a = address_from_public_key(
            public_key_from_private_key(KEY_A)
        )
        with self.assertRaises(ValueError):
            sign_transaction_v2(
                tx, NETWORK, [(20, address_a)], [KEY_B]
            )


if __name__ == "__main__":
    unittest.main()
