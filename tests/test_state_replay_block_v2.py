import unittest

from src.chain_v2 import ChainV2
from src.block_v2 import BlockV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.crypto_v2 import (
    address_from_public_key,
    public_key_from_private_key,
    sign_transaction_v2,
)
from src.state_replay_v2 import rebuild_utxo
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2


NETWORK_ID = "kopi-mainnet-1"
PRIVATE_KEY = "01".zfill(64)
PUBLIC_KEY = public_key_from_private_key(PRIVATE_KEY)
ADDRESS_A = address_from_public_key(PUBLIC_KEY)
ADDRESS_B = address_from_public_key(
    public_key_from_private_key("02".zfill(64))
)
GENESIS_OUTPOINT = OutPoint("a" * 64, 0)


def make_transaction_block(transaction):
    txids = [transaction.txid()]
    header = BlockHeader(
        version=1,
        previous_hash="00" * 32,
        merkle_root_hash=merkle_root(txids),
        timestamp=100,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise RuntimeError("Gagal menambang blok tes")

    return BlockV2(
        height=0,
        header=header,
        txids=txids,
        transactions=(transaction,),
    )


class StateReplayBlockTests(unittest.TestCase):
    def test_replay_spends_genesis_and_creates_recipient_output(self):
        transaction = TransactionV2(
            inputs=[TxInput(outpoint=GENESIS_OUTPOINT)],
            outputs=[TxOutput(80, ADDRESS_B)],
        )
        signed = sign_transaction_v2(
            transaction,
            NETWORK_ID,
            [(100, ADDRESS_A)],
            [PRIVATE_KEY],
        )
        block = make_transaction_block(signed)

        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
        chain.add_block(block, max_timestamp=200)

        rebuilt = rebuild_utxo(
            chain,
            [(GENESIS_OUTPOINT, 100, ADDRESS_A)],
            network_id=NETWORK_ID,
        )

        self.assertIsNone(rebuilt.get(GENESIS_OUTPOINT))
        self.assertEqual(len(rebuilt), 1)

        recipient_outpoint = OutPoint(signed.txid(), 0)
        recipient = rebuilt.get(recipient_outpoint)
        self.assertIsNotNone(recipient)
        self.assertEqual(recipient.amount, 80)
        self.assertEqual(recipient.recipient_address, ADDRESS_B)

    def test_replay_rejects_missing_genesis_input(self):
        transaction = TransactionV2(
            inputs=[TxInput(outpoint=OutPoint("b" * 64, 0))],
            outputs=[TxOutput(80, ADDRESS_B)],
        )
        signed = sign_transaction_v2(
            transaction,
            NETWORK_ID,
            [(100, ADDRESS_A)],
            [PRIVATE_KEY],
        )
        block = make_transaction_block(signed)

        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
        chain.add_block(block, max_timestamp=200)

        with self.assertRaises(ValueError):
            rebuild_utxo(
                chain,
                [(GENESIS_OUTPOINT, 100, ADDRESS_A)],
                network_id=NETWORK_ID,
            )


if __name__ == "__main__":
    unittest.main()
