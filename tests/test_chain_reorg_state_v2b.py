import unittest

from src.chain_v2 import ChainV2
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.block_v2 import BlockV2
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2
from src.fork_choice_v2 import select_best_chain
from src.state_replay_v2 import rebuild_utxo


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

GENESIS_OUTPOINT = OutPoint("00" * 32, 0)


def signed_spend(outpoint, amount, source_address, private_key,
                 destination_address, output_amount):
    tx = TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[TxOutput(output_amount, destination_address)],
    )
    return sign_transaction_v2(
        tx,
        NETWORK_ID,
        [(amount, source_address)],
        [private_key],
    )



def make_block(height, previous_hash, timestamp, tx):
    transactions = []
    if height > 0:
        transactions.append(CoinbaseV2(
            network_id=NETWORK_ID,
            height=height,
            miner_address=ADDRESS_A,
            subsidy=block_subsidy(height),
            fees=10,
        ))
    transactions.append(tx)
    txids = [item.txid() for item in transactions]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100000):
        raise RuntimeError("Nonce valid tidak ditemukan")
    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=tuple(transactions),
    )

class TestChainReorgStateV2B(unittest.TestCase):
    def test_winning_branch_gets_its_own_rebuilt_utxo(self):
        # Transaksi pada blok bersama: 100 -> 90.
        tx0 = signed_spend(
            GENESIS_OUTPOINT, 100, ADDRESS_A, PRIVATE_KEY_A,
            ADDRESS_B, 90,
        )
        block0 = make_block(0, "00" * 32, 100, tx0)

        # Cabang A: 90 -> 80, lalu berhenti.
        tx_a1 = signed_spend(
            OutPoint(tx0.txid(), 0), 90, ADDRESS_B, PRIVATE_KEY_B,
            ADDRESS_A, 80,
        )
        block_a1 = make_block(1, block0.header.hash_hex(), 101, tx_a1)

        chain_a = ChainV2(
            pow_limit_bits=TEST_POW_LIMIT_BITS,
            initial_bits=TEST_POW_LIMIT_BITS,
        )
        chain_a.add_block(block0, max_timestamp=100)
        chain_a.add_block(block_a1, max_timestamp=101)

        # Cabang B: memakai blok bersama yang sama, tetapi berlanjut.
        tx_b1 = signed_spend(
            OutPoint(tx0.txid(), 0), 90, ADDRESS_B, PRIVATE_KEY_B,
            ADDRESS_C, 80,
        )
        block_b1 = make_block(1, block0.header.hash_hex(), 101, tx_b1)

        tx_b2 = signed_spend(
            OutPoint(tx_b1.txid(), 0), 80, ADDRESS_C, PRIVATE_KEY_C,
            ADDRESS_B, 70,
        )
        block_b2 = make_block(2, block_b1.header.hash_hex(), 102, tx_b2)

        chain_b = ChainV2(
            pow_limit_bits=TEST_POW_LIMIT_BITS,
            initial_bits=TEST_POW_LIMIT_BITS,
        )
        chain_b.add_block(block0, max_timestamp=100)
        chain_b.add_block(block_b1, max_timestamp=101)
        chain_b.add_block(block_b2, max_timestamp=102)

        # Fork choice harus memilih cabang B karena chainwork lebih tinggi.
        winner = select_best_chain([chain_a, chain_b])
        self.assertEqual(winner.tip().hash_hex(), chain_b.tip().hash_hex())
        self.assertGreater(chain_b.chainwork(), chain_a.chainwork())

        # Bangun ulang UTXO dari genesis dan seluruh transaksi cabang pemenang.
        rebuilt = rebuild_utxo(
            winner,
            [(GENESIS_OUTPOINT, 100, ADDRESS_A)],
            network_id=NETWORK_ID,
        )

        # Hanya output terakhir cabang B yang masih tersedia: 70 ke ADDRESS_B.
        self.assertEqual(len(rebuilt), 3)
        final_outpoint = OutPoint(tx_b2.txid(), 0)
        final_entry = rebuilt.get(final_outpoint)

        self.assertIsNotNone(final_entry)
        self.assertEqual(final_entry.amount, 70)
        self.assertEqual(final_entry.recipient_address, ADDRESS_B)

        # Output khusus cabang A tidak boleh muncul di state pemenang.
        self.assertIsNone(rebuilt.get(OutPoint(tx_a1.txid(), 0)))


if __name__ == "__main__":
    unittest.main()
