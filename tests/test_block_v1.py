import unittest
from dataclasses import replace

from src.block_v1 import BlockV1
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.coinbase_v1 import CoinbaseV1, CoinbaseOutputV1
from src.coinbase_validation_v1 import validate_coinbase_v1
from src.subsidy_v1 import INITIAL_SUBSIDY
from src.transaction_v1 import TransactionV1, TxInputV1, TxOutputV1
from src.crypto_v1 import (
    public_key_from_private_key,
    key_hash_from_public_key,
    sign_transaction_input,
)
from src.utxo_v1 import OutPointV1, UTXOSetV1


NETWORK = "kopi-mainnet-1"
KEY1 = f"{1:064x}"
KEY2 = f"{2:064x}"
PUB1 = public_key_from_private_key(KEY1)
PUB2 = public_key_from_private_key(KEY2)
HASH1 = key_hash_from_public_key(PUB1)
HASH2 = key_hash_from_public_key(PUB2)
FUNDING_TXID = "12" * 32


def mine_block(height, transactions, previous_hash="00" * 32):
    txids = [tx.txid() for tx in transactions]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=100,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise AssertionError("Gagal menambang header tes")
    return BlockV1(height, header, tuple(transactions))


def make_coinbase(height=1, amount=INITIAL_SUBSIDY, recipient=HASH1):
    return CoinbaseV1(
        block_height=height,
        extra_nonce=b"test",
        outputs=(CoinbaseOutputV1(amount, recipient),),
    )


def make_first_tx():
    tx = TransactionV1(
        inputs=(TxInputV1(FUNDING_TXID, 0, PUB1, b"\x30\x01"),),
        outputs=(TxOutputV1(70, HASH2),),
    )
    return sign_transaction_input(tx, NETWORK, 0, 100, HASH1, KEY1)


def make_second_tx(first_tx):
    tx = TransactionV1(
        inputs=(TxInputV1(first_tx.txid(), 0, PUB2, b"\x30\x01"),),
        outputs=(TxOutputV1(50, HASH1),),
    )
    return sign_transaction_input(tx, NETWORK, 0, 70, HASH2, KEY2)


class BlockV1Tests(unittest.TestCase):
    def test_valid_empty_genesis(self):
        block = mine_block(0, ())
        self.assertTrue(block.validate(
            TEST_POW_LIMIT_BITS,
            expected_height=0,
            expected_previous_hash="00" * 32,
            max_timestamp=200,
        ))

    def test_genesis_does_not_accept_transactions(self):
        tx = make_first_tx()
        block = mine_block(0, (tx,))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_valid_coinbase_block(self):
        block = mine_block(1, (make_coinbase(),))
        self.assertTrue(block.validate(TEST_POW_LIMIT_BITS, expected_height=1))

    def test_reject_wrong_height(self):
        block = mine_block(1, (make_coinbase(),))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS, expected_height=2)

    def test_reject_wrong_previous_hash(self):
        block = mine_block(1, (make_coinbase(),))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS, expected_previous_hash="11" * 32)

    def test_reject_wrong_merkle_root(self):
        block = mine_block(1, (make_coinbase(),))
        block.header.merkle_root = "33" * 32
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_future_timestamp(self):
        block = mine_block(1, (make_coinbase(),))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS, max_timestamp=50)

    def test_reject_negative_height(self):
        block = mine_block(0, ())
        block.height = -1
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_duplicate_txid(self):
        coinbase = make_coinbase()
        block = mine_block(1, (coinbase, coinbase))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_missing_coinbase(self):
        tx = make_first_tx()
        block = mine_block(1, (tx,))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_coinbase_not_first(self):
        tx = make_first_tx()
        coinbase = make_coinbase()
        block = mine_block(1, (tx, coinbase))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_wrong_coinbase_height(self):
        block = mine_block(2, (make_coinbase(height=1),))
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)

    def test_reject_non_tuple_transactions(self):
        block = mine_block(1, (make_coinbase(),))
        block.transactions = [make_coinbase()]
        with self.assertRaises(ValueError):
            block.validate(TEST_POW_LIMIT_BITS)


    def test_reject_mutated_header_fields(self):
        cases = (
            ("timestamp", -1),
            ("nonce", True),
            ("version", 0x100000000),
            ("bits", True),
            ("previous_hash", "xyz"),
            ("merkle_root", "G" * 64),
        )
        for field, invalid_value in cases:
            with self.subTest(field=field):
                block = mine_block(1, (make_coinbase(),))
                setattr(block.header, field, invalid_value)
                with self.assertRaises(ValueError):
                    block.validate(TEST_POW_LIMIT_BITS)

class BlockV1UTXOIntegrationTests(unittest.TestCase):
    def make_utxos(self):
        utxos = UTXOSetV1(max_money=10**12)
        utxos.add_genesis_output(OutPointV1(FUNDING_TXID, 0), 100, HASH1)
        return utxos

    def make_block(self, transactions, height=1):
        return mine_block(height, transactions)

    def apply_block(self, block, utxos):
        return block.validate_and_apply(
            utxos,
            network_id=NETWORK,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
            expected_height=block.height,
            expected_previous_hash="00" * 32,
            max_timestamp=200,
        )

    def test_valid_block_applies_chained_transactions_and_coinbase(self):
        utxos = self.make_utxos()
        first = make_first_tx()
        second = make_second_tx(first)
        coinbase = make_coinbase(amount=INITIAL_SUBSIDY + 50)
        block = self.make_block((coinbase, first, second))

        total_fees = self.apply_block(block, utxos)

        self.assertEqual(total_fees, 50)
        self.assertIsNone(utxos.get(OutPointV1(FUNDING_TXID, 0)))
        self.assertIsNone(utxos.get(OutPointV1(first.txid(), 0)))
        self.assertEqual(utxos.get(OutPointV1(second.txid(), 0)).amount, 50)
        self.assertEqual(utxos.get(OutPointV1(coinbase.txid(), 0)).amount,
                         INITIAL_SUBSIDY + 50)
        self.assertEqual(utxos.issued_supply, 100 + INITIAL_SUBSIDY)

    def test_invalid_later_transaction_rolls_back_utxo_and_supply(self):
        utxos = self.make_utxos()
        first = make_first_tx()
        second = make_second_tx(first)
        txin = second.inputs[0]
        bad_signature = txin.signature[:-1] + bytes([txin.signature[-1] ^ 1])
        bad_second = replace(second, inputs=(replace(txin, signature=bad_signature),))
        coinbase = make_coinbase(amount=INITIAL_SUBSIDY + 50)
        block = self.make_block((coinbase, first, bad_second))
        original = utxos.get(OutPointV1(FUNDING_TXID, 0))
        original_supply = utxos.issued_supply

        with self.assertRaises(ValueError):
            self.apply_block(block, utxos)

        self.assertEqual(len(utxos), 1)
        self.assertEqual(utxos.get(OutPointV1(FUNDING_TXID, 0)), original)
        self.assertEqual(utxos.issued_supply, original_supply)
        self.assertIsNone(utxos.get(OutPointV1(first.txid(), 0)))
        self.assertIsNone(utxos.get(OutPointV1(coinbase.txid(), 0)))

    def test_invalid_block_does_not_change_utxo(self):
        utxos = self.make_utxos()
        original = utxos.get(OutPointV1(FUNDING_TXID, 0))
        original_supply = utxos.issued_supply
        block = self.make_block((make_coinbase(amount=INITIAL_SUBSIDY + 1),))

        with self.assertRaises(ValueError):
            self.apply_block(block, utxos)

        self.assertEqual(utxos.get(OutPointV1(FUNDING_TXID, 0)), original)
        self.assertEqual(utxos.issued_supply, original_supply)
        self.assertEqual(len(utxos), 1)

    def test_genesis_application_does_not_issue_coins(self):
        utxos = self.make_utxos()
        original_supply = utxos.issued_supply
        block = self.make_block((), height=0)
        fees = self.apply_block(block, utxos)
        self.assertEqual(fees, 0)
        self.assertEqual(utxos.issued_supply, original_supply)
        self.assertEqual(len(utxos), 1)

    def test_coinbase_validation_rejects_excess_reward(self):
        coinbase = make_coinbase(amount=INITIAL_SUBSIDY + 1)
        with self.assertRaises(ValueError):
            validate_coinbase_v1(
                coinbase,
                block_height=1,
                total_fees=0,
                current_money_supply=0,
            )


if __name__ == "__main__":
    unittest.main()
