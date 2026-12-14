import unittest

from ecdsa import SECP256k1, SigningKey

from src.crypto_v1 import (
    public_key_from_private_key,
    key_hash_from_public_key,
    sign_digest,
    verify_digest,
    sign_transaction_input,
)
from src.transaction_v1 import (
    TransactionV1,
    TxInputV1,
    TxOutputV1,
)


PRIVATE_KEY = f"{1:064x}"


class CryptoV1Tests(unittest.TestCase):
    def setUp(self):
        self.public_key = public_key_from_private_key(PRIVATE_KEY)
        self.digest = bytes.fromhex("ab" * 32)

    def test_public_key_is_compressed(self):
        self.assertEqual(len(self.public_key), 33)
        self.assertIn(self.public_key[0], (2, 3))

    def test_hash160_length(self):
        self.assertEqual(len(key_hash_from_public_key(self.public_key)), 20)

    def test_sign_and_verify_digest(self):
        signature = sign_digest(PRIVATE_KEY, self.digest)
        self.assertTrue(
            verify_digest(self.public_key, signature, self.digest)
        )

    def test_signature_is_deterministic(self):
        a = sign_digest(PRIVATE_KEY, self.digest)
        b = sign_digest(PRIVATE_KEY, self.digest)
        self.assertEqual(a, b)

    def test_changed_digest_is_rejected(self):
        signature = sign_digest(PRIVATE_KEY, self.digest)
        changed = bytes.fromhex("ac" * 32)
        self.assertFalse(
            verify_digest(self.public_key, signature, changed)
        )

    def test_wrong_public_key_is_rejected(self):
        signature = sign_digest(PRIVATE_KEY, self.digest)
        other_key = SigningKey.from_secret_exponent(
            2, curve=SECP256k1
        ).get_verifying_key().to_string(encoding="compressed")

        self.assertFalse(
            verify_digest(other_key, signature, self.digest)
        )

    def test_transaction_input_signing(self):
        key_hash = key_hash_from_public_key(self.public_key)
        tx = TransactionV1(
            inputs=(
                TxInputV1(
                    previous_txid="01" * 32,
                    previous_output_index=0,
                    public_key=self.public_key,
                    signature=b"\x30\x01",
                ),
            ),
            outputs=(
                TxOutputV1(900, b"\x22" * 20),
            ),
        )

        signed = sign_transaction_input(
            tx,
            "kopi-mainnet-1",
            0,
            1000,
            key_hash,
            PRIVATE_KEY,
        )

        txin = signed.inputs[0]
        digest = signed.signing_digest(
            "kopi-mainnet-1", 0, 1000, key_hash
        )

        self.assertEqual(txin.public_key, self.public_key)
        self.assertTrue(
            verify_digest(txin.public_key, txin.signature, digest)
        )

    def test_wrong_utxo_owner_is_rejected(self):
        tx = TransactionV1(
            inputs=(
                TxInputV1(
                    "01" * 32, 0, self.public_key, b"\x30\x01"
                ),
            ),
            outputs=(TxOutputV1(900, b"\x22" * 20),),
        )

        with self.assertRaises(ValueError):
            sign_transaction_input(
                tx,
                "kopi-mainnet-1",
                0,
                1000,
                b"\x00" * 20,
                PRIVATE_KEY,
            )


if __name__ == "__main__":
    unittest.main()


class CryptoV1AdversarialTests(unittest.TestCase):
    def setUp(self):
        self.private_key = f"{1:064x}"
        self.public_key = public_key_from_private_key(
            self.private_key
        )
        self.digest = bytes.fromhex("ab" * 32)
        self.signature = sign_digest(
            self.private_key, self.digest
        )

    def test_modified_signature_rejected(self):
        damaged = self.signature[:-1] + bytes(
            [self.signature[-1] ^ 1]
        )
        self.assertFalse(
            verify_digest(self.public_key, damaged, self.digest)
        )

    def test_empty_signature_rejected(self):
        self.assertFalse(
            verify_digest(self.public_key, b"", self.digest)
        )

    def test_wrong_digest_length_rejected(self):
        self.assertFalse(
            verify_digest(self.public_key, self.signature, b"\x01")
        )

    def test_invalid_public_key_rejected(self):
        self.assertFalse(
            verify_digest(b"\x02" + b"\x00" * 32,
                          self.signature, self.digest)
        )

    def test_signature_high_s_rejected(self):
        from ecdsa import SECP256k1
        from ecdsa.util import sigdecode_der, sigencode_der

        r, s = sigdecode_der(
            self.signature, SECP256k1.order
        )
        high_s = SECP256k1.order - s
        malleable_signature = sigencode_der(
            r, high_s, SECP256k1.order
        )

        self.assertFalse(
            verify_digest(
                self.public_key,
                malleable_signature,
                self.digest,
            )
        )
