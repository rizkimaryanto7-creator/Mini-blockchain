import unittest

from src.crypto_v1 import (
    public_key_from_private_key,
    key_hash_from_public_key,
    sign_transaction_input,
)
from src.transaction_v1 import (
    TransactionV1,
    TxInputV1,
    TxOutputV1,
)
from src.utxo_v1 import (
    OutPointV1,
    UTXOSetV1,
)


KEY1 = f"{1:064x}"
KEY2 = f"{2:064x}"
PUB1 = public_key_from_private_key(KEY1)
PUB2 = public_key_from_private_key(KEY2)
HASH1 = key_hash_from_public_key(PUB1)
HASH2 = key_hash_from_public_key(PUB2)
FUNDING_TXID = "01" * 32


def make_transaction(
    amount=70,
    private_key=KEY1,
    owner_public_key=PUB1,
    destination_hash=HASH2,
):
    tx = TransactionV1(
        inputs=(
            TxInputV1(
                previous_txid=FUNDING_TXID,
                previous_output_index=0,
                public_key=owner_public_key,
                signature=b"\x30\x01",
            ),
        ),
        outputs=(
            TxOutputV1(amount, destination_hash),
        ),
    )

    return sign_transaction_input(
        tx,
        "kopi-mainnet-1",
        0,
        100,
        HASH1,
        private_key,
    )


def make_utxos():
    utxos = UTXOSetV1(max_money=1000)
    utxos.add_genesis_output(
        OutPointV1(FUNDING_TXID, 0),
        100,
        HASH1,
    )
    return utxos


class UTXOV1Tests(unittest.TestCase):
    def test_valid_transaction_spends_and_creates_output(self):
        utxos = make_utxos()
        tx = make_transaction()

        fee = utxos.apply_transaction(
            tx, network_id="kopi-mainnet-1"
        )

        self.assertEqual(fee, 30)
        self.assertIsNone(
            utxos.get(OutPointV1(FUNDING_TXID, 0))
        )

        created = utxos.get(OutPointV1(tx.txid(), 0))
        self.assertIsNotNone(created)
        self.assertEqual(created.amount, 70)
        self.assertEqual(created.recipient_key_hash, HASH2)

    def test_rejects_double_spend(self):
        utxos = make_utxos()
        tx = make_transaction()

        utxos.apply_transaction(tx, network_id="kopi-mainnet-1")

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                tx, network_id="kopi-mainnet-1"
            )

    def test_rejects_missing_utxo(self):
        utxos = UTXOSetV1(max_money=1000)

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_transaction(),
                network_id="kopi-mainnet-1",
            )

    def test_rejects_wrong_network_signature(self):
        utxos = make_utxos()
        tx = make_transaction()

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                tx, network_id="kopi-testnet-1"
            )

    def test_rejects_wrong_owner_key(self):
        utxos = make_utxos()

        # Signature dibuat oleh KEY1, lalu public key diganti KEY2.
        from dataclasses import replace

        tx = make_transaction()
        tx = replace(
            tx,
            inputs=(replace(tx.inputs[0], public_key=PUB2),),
        )

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                tx, network_id="kopi-mainnet-1"
            )

    def test_rejects_output_greater_than_input(self):
        utxos = make_utxos()

        # Output 101, sedangkan UTXO yang tersedia hanya 100.
        tx = make_transaction(amount=101)

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                tx, network_id="kopi-mainnet-1"
            )

        self.assertIsNotNone(
            utxos.get(OutPointV1(FUNDING_TXID, 0))
        )
        self.assertEqual(len(utxos), 1)

    def test_invalid_signature_does_not_change_state(self):
        utxos = make_utxos()
        tx = make_transaction()

        txin = tx.inputs[0]
        corrupted_signature = txin.signature[:-1] + bytes(
            [txin.signature[-1] ^ 1]
        )

        from dataclasses import replace

        bad_tx = replace(
            tx,
            inputs=(
                replace(txin, signature=corrupted_signature),
            ),
        )

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                bad_tx, network_id="kopi-mainnet-1"
            )

        self.assertEqual(len(utxos), 1)
        self.assertIsNotNone(
            utxos.get(OutPointV1(FUNDING_TXID, 0))
        )

    def test_rejects_invalid_network_id(self):
        utxos = make_utxos()

        with self.assertRaises(ValueError):
            utxos.apply_transaction(
                make_transaction(),
                network_id="unknown-network",
            )


if __name__ == "__main__":
    unittest.main()


class UTXOV1SecurityTests(unittest.TestCase):
    def test_multi_input_spend_and_fee(self):
        utxos = UTXOSetV1(max_money=1000)
        utxos.add_genesis_output(OutPointV1("11" * 32, 0), 60, HASH1)
        utxos.add_genesis_output(OutPointV1("22" * 32, 1), 50, HASH1)

        tx = TransactionV1(
            inputs=(
                TxInputV1("11" * 32, 0, PUB1, b"\x30\x01"),
                TxInputV1("22" * 32, 1, PUB1, b"\x30\x01"),
            ),
            outputs=(TxOutputV1(100, HASH2),),
        )

        tx = sign_transaction_input(
            tx, "kopi-mainnet-1", 0, 60, HASH1, KEY1
        )
        tx = sign_transaction_input(
            tx, "kopi-mainnet-1", 1, 50, HASH1, KEY1
        )

        fee = utxos.apply_transaction(tx, network_id="kopi-mainnet-1")

        self.assertEqual(fee, 10)
        self.assertIsNone(utxos.get(OutPointV1("11" * 32, 0)))
        self.assertIsNone(utxos.get(OutPointV1("22" * 32, 1)))
        self.assertEqual(utxos.get(OutPointV1(tx.txid(), 0)).amount, 100)

    def test_failed_transaction_does_not_change_utxo_state(self):
        utxos = UTXOSetV1(max_money=1000)
        source = OutPointV1("33" * 32, 0)
        utxos.add_genesis_output(source, 100, HASH1)

        before_count = len(utxos)
        before_entry = utxos.get(source)

        tx = TransactionV1(
            inputs=(
                TxInputV1("33" * 32, 0, PUB1, b"\x30\x01"),
            ),
            outputs=(TxOutputV1(70, HASH2),),
        )

        # Signature sengaja tidak valid.
        with self.assertRaises(ValueError):
            utxos.apply_transaction(tx, network_id="kopi-mainnet-1")

        self.assertEqual(len(utxos), before_count)
        self.assertEqual(utxos.get(source), before_entry)


class UTXOSupplyLimitTests(unittest.TestCase):
    def test_genesis_issuance_respects_historical_supply_after_fee(self):
        utxos = UTXOSetV1(max_money=100)
        funding = OutPointV1(FUNDING_TXID, 0)

        utxos.add_genesis_output(funding, 100, HASH1)

        # Output 90 dari input 100 menghasilkan biaya 10.
        tx = make_transaction(amount=90)
        fee = utxos.apply_transaction(
            tx, network_id="kopi-mainnet-1"
        )

        self.assertEqual(fee, 10)
        self.assertEqual(utxos.issued_supply, 100)

        # UTXO aktif hanya 90, tetapi suplai historis sudah 100.
        with self.assertRaises(ValueError):
            utxos.add_genesis_output(
                OutPointV1("43" * 32, 0), 1, HASH1
            )

        self.assertEqual(utxos.issued_supply, 100)
        self.assertIsNone(utxos.get(OutPointV1("43" * 32, 0)))

    def test_genesis_outputs_cannot_exceed_max_money(self):
        utxos = UTXOSetV1(max_money=100)

        first = OutPointV1("41" * 32, 0)
        second = OutPointV1("42" * 32, 0)

        utxos.add_genesis_output(first, 60, HASH1)

        with self.assertRaises(ValueError):
            utxos.add_genesis_output(second, 50, HASH1)

        self.assertEqual(len(utxos), 1)
        self.assertEqual(utxos.get(first).amount, 60)
        self.assertIsNone(utxos.get(second))


class UTXOInputValidationTests(unittest.TestCase):
    def test_rejects_boolean_genesis_amount(self):
        utxos = UTXOSetV1(max_money=100)

        with self.assertRaises(ValueError):
            utxos.add_genesis_output(
                OutPointV1("51" * 32, 0), True, HASH1
            )

        self.assertEqual(len(utxos), 0)

    def test_rejects_invalid_outpoint_index_type(self):
        with self.assertRaises(ValueError):
            OutPointV1("52" * 32, True).validate()

    def test_rejects_invalid_max_money_type(self):
        with self.assertRaises(ValueError):
            UTXOSetV1(max_money=True)


class UTXOAtomicBlockTests(unittest.TestCase):
    def _make_second_transaction(self, first_tx, amount=50):
        tx = TransactionV1(
            inputs=(
                TxInputV1(
                    first_tx.txid(), 0, PUB2, b"\x30\x01"
                ),
            ),
            outputs=(TxOutputV1(amount, HASH1),),
        )
        return sign_transaction_input(
            tx, "kopi-mainnet-1", 0, 70, HASH2, KEY2
        )

    def test_chained_transactions_in_one_block(self):
        utxos = make_utxos()
        first_tx = make_transaction(amount=70)
        second_tx = self._make_second_transaction(first_tx)

        fees = utxos.apply_transactions_atomically(
            (first_tx, second_tx),
            network_id="kopi-mainnet-1",
        )

        self.assertEqual(fees, 50)
        self.assertIsNone(utxos.get(OutPointV1(FUNDING_TXID, 0)))
        self.assertIsNone(utxos.get(OutPointV1(first_tx.txid(), 0)))

        final_output = utxos.get(OutPointV1(second_tx.txid(), 0))
        self.assertIsNotNone(final_output)
        self.assertEqual(final_output.amount, 50)
        self.assertEqual(final_output.recipient_key_hash, HASH1)
        self.assertEqual(len(utxos), 1)

    def test_double_spend_inside_block_rolls_back(self):
        utxos = make_utxos()
        tx = make_transaction(amount=70)
        original = utxos.get(OutPointV1(FUNDING_TXID, 0))

        with self.assertRaises(ValueError):
            utxos.apply_transactions_atomically(
                (tx, tx), network_id="kopi-mainnet-1"
            )

        self.assertEqual(len(utxos), 1)
        self.assertEqual(
            utxos.get(OutPointV1(FUNDING_TXID, 0)), original
        )
        self.assertIsNone(utxos.get(OutPointV1(tx.txid(), 0)))

    def test_invalid_later_transaction_rolls_back_all(self):
        from dataclasses import replace

        utxos = make_utxos()
        first_tx = make_transaction(amount=70)
        second_tx = self._make_second_transaction(first_tx)
        second_input = second_tx.inputs[0]

        bad_signature = second_input.signature[:-1] + bytes(
            [second_input.signature[-1] ^ 1]
        )
        bad_tx = replace(
            second_tx,
            inputs=(replace(second_input, signature=bad_signature),),
        )
        original = utxos.get(OutPointV1(FUNDING_TXID, 0))

        with self.assertRaises(ValueError):
            utxos.apply_transactions_atomically(
                (first_tx, bad_tx),
                network_id="kopi-mainnet-1",
            )

        self.assertEqual(len(utxos), 1)
        self.assertEqual(
            utxos.get(OutPointV1(FUNDING_TXID, 0)), original
        )
        self.assertIsNone(utxos.get(OutPointV1(first_tx.txid(), 0)))
        self.assertIsNone(utxos.get(OutPointV1(second_tx.txid(), 0)))
