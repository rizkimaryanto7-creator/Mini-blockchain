import unittest

from src.chain_v2 import ChainV2
from src.block_v2 import BlockV2
from src.coinbase_v2 import CoinbaseV2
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
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2


NETWORK_ID = "kopi-mainnet-1"
PRIVATE_KEY_A = "01".zfill(64)
PRIVATE_KEY_B = "02".zfill(64)
ADDRESS_A = address_from_public_key(
    public_key_from_private_key(PRIVATE_KEY_A)
)
ADDRESS_B = address_from_public_key(
    public_key_from_private_key(PRIVATE_KEY_B)
)
ADDRESS_C = address_from_public_key(
    public_key_from_private_key("03".zfill(64))
)
GENESIS_OUTPOINT = OutPoint("a" * 64, 0)


def make_block(height, previous_hash, timestamp, transaction, fee=0):
    transactions = [transaction]

    if height > 0:
        coinbase = CoinbaseV2(
            network_id=NETWORK_ID,
            height=height,
            miner_address=ADDRESS_A,
            subsidy=block_subsidy(height),
            fees=fee,
        )
        transactions.insert(0, coinbase)

    txids = [tx.txid() for tx in transactions]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise RuntimeError("Gagal menambang blok tes")

    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=tuple(transactions),
    )


class StateReplayMultiBlockTests(unittest.TestCase):
    def test_second_block_spends_output_from_first_block(self):
        tx1 = TransactionV2(
            inputs=[TxInput(outpoint=GENESIS_OUTPOINT)],
            outputs=[TxOutput(90, ADDRESS_B)],
        )
        signed1 = sign_transaction_v2(
            tx1,
            NETWORK_ID,
            [(100, ADDRESS_A)],
            [PRIVATE_KEY_A],
        )
        block1 = make_block(
            0, "00" * 32, 100, signed1
        )

        first_output = OutPoint(signed1.txid(), 0)

        tx2 = TransactionV2(
            inputs=[TxInput(outpoint=first_output)],
            outputs=[TxOutput(70, ADDRESS_C)],
        )
        signed2 = sign_transaction_v2(
            tx2,
            NETWORK_ID,
            [(90, ADDRESS_B)],
            [PRIVATE_KEY_B],
        )
        block2 = make_block(
            1, block1.header.hash_hex(), 101, signed2, fee=20
        )

        chain = ChainV2(
            pow_limit_bits=TEST_POW_LIMIT_BITS
        )
        chain.add_block(block1, max_timestamp=200)
        chain.add_block(block2, max_timestamp=200)

        rebuilt = rebuild_utxo(
            chain,
            [(GENESIS_OUTPOINT, 100, ADDRESS_A)],
            network_id=NETWORK_ID,
        )

        self.assertIsNone(rebuilt.get(GENESIS_OUTPOINT))
        self.assertIsNone(rebuilt.get(first_output))
        self.assertEqual(len(rebuilt), 2)

        final_output = OutPoint(signed2.txid(), 0)
        result = rebuilt.get(final_output)
        self.assertIsNotNone(result)
        self.assertEqual(result.amount, 70)
        self.assertEqual(result.recipient_address, ADDRESS_C)


if __name__ == "__main__":
    unittest.main()
