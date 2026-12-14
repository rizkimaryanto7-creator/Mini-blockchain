import unittest

from src.crypto_v1 import (
    public_key_from_private_key,
    key_hash_from_public_key,
    sign_transaction_input,
)
from src.transaction_v1 import TransactionV1, TxInputV1, TxOutputV1
from src.utxo_v1 import OutPointV1, UTXOEntryV1, UTXOSetV1


KEY1 = f"{1:064x}"
KEY2 = f"{2:064x}"
PUB1 = public_key_from_private_key(KEY1)
PUB2 = public_key_from_private_key(KEY2)
HASH1 = key_hash_from_public_key(PUB1)
HASH2 = key_hash_from_public_key(PUB2)
COINBASE_TXID = "ab" * 32
NETWORK_ID = "kopi-mainnet-1"


def make_coinbase_utxos():
    utxos = UTXOSetV1(max_money=1000)
    outpoint = OutPointV1(COINBASE_TXID, 0)
    utxos._entries[outpoint] = UTXOEntryV1(
        amount=100,
        recipient_key_hash=HASH1,
        is_coinbase=True,
        created_height=10,
    )
    return utxos


def make_spend_transaction():
    tx = TransactionV1(
        inputs=(
            TxInputV1(
                previous_txid=COINBASE_TXID,
                previous_output_index=0,
                public_key=PUB1,
                signature=b"\\x30\\x01",
            ),
        ),
        outputs=(TxOutputV1(90, HASH2),),
    )
    return sign_transaction_input(
        tx,
        NETWORK_ID,
        0,
        100,
        HASH1,
        KEY1,
    )


class TestCoinbaseMaturityV1(unittest.TestCase):
    def test_coinbase_spend_rejected_before_maturity(self):
        utxos = make_coinbase_utxos()
        tx = make_spend_transaction()
        before = dict(utxos._entries)

        with self.assertRaisesRegex(ValueError, "belum matang"):
            utxos.apply_transaction(
                tx, network_id=NETWORK_ID, block_height=109
            )

        self.assertEqual(utxos._entries, before)

    def test_coinbase_spend_allowed_at_maturity_height(self):
        utxos = make_coinbase_utxos()
        tx = make_spend_transaction()

        fee = utxos.apply_transaction(
            tx, network_id=NETWORK_ID, block_height=110
        )

        self.assertEqual(fee, 10)
        self.assertNotIn(
            OutPointV1(COINBASE_TXID, 0), utxos._entries
        )
        self.assertIn(
            OutPointV1(tx.txid(), 0), utxos._entries
        )

    def test_coinbase_spend_requires_block_height(self):
        utxos = make_coinbase_utxos()
        tx = make_spend_transaction()
        before = dict(utxos._entries)

        with self.assertRaisesRegex(ValueError, "block_height wajib"):
            utxos.apply_transaction(tx, network_id=NETWORK_ID)

        self.assertEqual(utxos._entries, before)


    def test_atomic_batch_rolls_back_on_immature_coinbase(self):
        utxos = make_coinbase_utxos()
        tx = make_spend_transaction()
        before = dict(utxos._entries)

        with self.assertRaisesRegex(ValueError, "belum matang"):
            utxos.apply_transactions_atomically(
                [tx], network_id=NETWORK_ID, block_height=109
            )

        self.assertEqual(utxos._entries, before)

    def test_atomic_batch_requires_block_height_for_coinbase(self):
        utxos = make_coinbase_utxos()
        tx = make_spend_transaction()
        before = dict(utxos._entries)

        with self.assertRaisesRegex(ValueError, "block_height wajib"):
            utxos.apply_transactions_atomically(
                [tx], network_id=NETWORK_ID
            )

        self.assertEqual(utxos._entries, before)


if __name__ == "__main__":
    unittest.main()
