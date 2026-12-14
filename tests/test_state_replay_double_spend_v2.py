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
PRIVATE_KEY_C = "03".zfill(64)

ADDRESS_A = address_from_public_key(
    public_key_from_private_key(PRIVATE_KEY_A)
)
ADDRESS_B = address_from_public_key(
    public_key_from_private_key(PRIVATE_KEY_B)
)
ADDRESS_C = address_from_public_key(
    public_key_from_private_key(PRIVATE_KEY_C)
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


class StateReplayDoubleSpendTests(unittest.TestCase):
    def test_replay_rejects_cross_block_double_spend(self):
        # Blok pertama membelanjakan UTXO genesis.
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

        # Dua transaksi berbeda mencoba membelanjakan output
        # yang sama dari blok pertama.
        shared_output = OutPoint(signed1.txid(), 0)

        tx2 = TransactionV2(
            inputs=[TxInput(outpoint=shared_output)],
            outputs=[TxOutput(80, ADDRESS_C)],
        )
        signed2 = sign_transaction_v2(
            tx2,
            NETWORK_ID,
            [(90, ADDRESS_B)],
            [PRIVATE_KEY_B],
        )

        tx3 = TransactionV2(
            inputs=[TxInput(outpoint=shared_output)],
            outputs=[TxOutput(70, ADDRESS_A)],
        )
        signed3 = sign_transaction_v2(
            tx3,
            NETWORK_ID,
            [(90, ADDRESS_B)],
            [PRIVATE_KEY_B],
        )

        block2 = make_block(
            1, block1.header.hash_hex(), 101, signed2, fee=10
        )
        block3 = make_block(
            2, block2.header.hash_hex(), 102, signed3, fee=20
        )

        chain = ChainV2(
            pow_limit_bits=TEST_POW_LIMIT_BITS
        )
        chain.add_block(block1, max_timestamp=200)
        chain.add_block(block2, max_timestamp=200)
        chain.add_block(block3, max_timestamp=200)

        # Chain berisi blok valid secara struktural/PoW,
        # tetapi replay state harus menolak double-spend.
        with self.assertRaises(ValueError):
            rebuild_utxo(
                chain,
                [(GENESIS_OUTPOINT, 100, ADDRESS_A)],
                network_id=NETWORK_ID,
            )


if __name__ == "__main__":
    unittest.main()
