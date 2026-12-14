import unittest

from src.transaction_v1 import (
    TransactionV1,
    TxInputV1,
    TxOutputV1,
    encode_compact_size,
    decode_compact_size,
)


def sample_tx():
    return TransactionV1(
        inputs=(
            TxInputV1(
                previous_txid="01" * 32,
                previous_output_index=2,
                public_key=b"\x02" + b"\x11" * 32,
                signature=b"\x30\x01",
            ),
        ),
        outputs=(
            TxOutputV1(
                amount=1000,
                recipient_key_hash=b"\x22" * 20,
            ),
        ),
    )


class TransactionV1Tests(unittest.TestCase):
    def test_compact_size_boundaries(self):
        cases = [
            (0, "00"),
            (252, "fc"),
            (253, "fdfd00"),
            (65535, "fdffff"),
            (65536, "fe00000100"),
        ]
        for value, expected_hex in cases:
            encoded = encode_compact_size(value)
            self.assertEqual(encoded.hex(), expected_hex)
            decoded, offset = decode_compact_size(encoded)
            self.assertEqual(decoded, value)
            self.assertEqual(offset, len(encoded))

    def test_reject_nonminimal_compact_size(self):
        with self.assertRaises(ValueError):
            decode_compact_size(bytes.fromhex("fdfc00"))

    def test_binary_serialization_is_deterministic(self):
        tx = sample_tx()
        self.assertEqual(tx.serialize(), tx.serialize())
        self.assertEqual(tx.serialize()[0], 0x00)
        self.assertEqual(len(tx.txid()), 64)

    def test_network_id_changes_signing_digest(self):
        tx = sample_tx()
        args = (0, 1000, b"\x22" * 20)
        mainnet = tx.signing_digest("kopi-mainnet-1", *args)
        testnet = tx.signing_digest("kopi-testnet-1", *args)
        self.assertNotEqual(mainnet, testnet)

    def test_output_change_changes_signing_digest(self):
        tx1 = sample_tx()
        tx2 = TransactionV1(
            inputs=tx1.inputs,
            outputs=(
                TxOutputV1(1001, b"\x22" * 20),
            ),
        )
        args = ("kopi-mainnet-1", 0, 1000, b"\x22" * 20)
        self.assertNotEqual(
            tx1.signing_digest(*args),
            tx2.signing_digest(*args),
        )

    def test_reject_unknown_network(self):
        with self.assertRaises(ValueError):
            sample_tx().signing_digest(
                "unknown-network", 0, 1000, b"\x22" * 20
            )


    def test_deserialize_round_trip(self):
        original = sample_tx()
        raw = original.serialize()
        decoded = TransactionV1.deserialize(raw)

        self.assertEqual(decoded.serialize(), raw)
        self.assertEqual(decoded.txid(), original.txid())

    def test_deserialize_rejects_trailing_bytes(self):
        raw = sample_tx().serialize() + b"\\x00"
        with self.assertRaises(ValueError):
            TransactionV1.deserialize(raw)

    def test_deserialize_rejects_truncated_transaction(self):
        raw = sample_tx().serialize()[:-1]
        with self.assertRaises(ValueError):
            TransactionV1.deserialize(raw)


if __name__ == "__main__":
    unittest.main()


class TransactionV1SizeLimitTests(unittest.TestCase):
    def test_rejects_transaction_over_max_size(self):
        from src.transaction_v1 import (
            MAX_TX_SIZE,
            TransactionV1,
            TxInputV1,
            TxOutputV1,
        )

        # Banyak signature berukuran maksimum untuk mendekati
        # batas ukuran transaksi, tanpa membutuhkan tanda tangan valid.
        txin = TxInputV1(
            previous_txid="01" * 32,
            previous_output_index=0,
            public_key=b"\x02" + b"\x11" * 32,
            signature=b"\x30" * 72,
        )
        txout = TxOutputV1(
            amount=1,
            recipient_key_hash=b"\x22" * 20,
        )

        tx = TransactionV1(
            inputs=tuple(
                TxInputV1(
                    previous_txid=i.to_bytes(32, "big").hex(),
                    previous_output_index=0,
                    public_key=b"\\x02" + b"\\x11" * 32,
                    signature=b"\\x30" * 72,
                )
                for i in range(1000)
            ),
            outputs=(txout,),
        )

        with self.assertRaises(ValueError):
            tx.serialize()

    def test_serialization_round_trip_is_stable(self):
        from src.transaction_v1 import TransactionV1

        # Gunakan transaksi valid yang sudah dibuat oleh fixture
        # jika file tes menyediakan fixture; tes ini berdiri sendiri.
        tx = TransactionV1(
            inputs=(
                TxInputV1(
                    previous_txid="03" * 32,
                    previous_output_index=0,
                    public_key=b"\x02" + b"\x11" * 32,
                    signature=b"\x30\x01",
                ),
            ),
            outputs=(
                TxOutputV1(
                    amount=1,
                    recipient_key_hash=b"\x44" * 20,
                ),
            ),
        )

        raw = tx.serialize()
        parsed = TransactionV1.deserialize(raw)

        self.assertEqual(parsed.serialize(), raw)
        self.assertEqual(parsed.txid(), tx.txid())
