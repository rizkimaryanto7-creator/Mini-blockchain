import unittest

from src.chain_v2 import ChainV2, ZERO_HASH
from src.block_v2 import BlockV2
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    compact_to_target,
    target_to_compact,
    merkle_root,
)
from src.crypto_v2 import (
    address_from_public_key,
    public_key_from_private_key,
    sign_transaction_v2,
)
from src.fork_choice_v2 import select_best_chain
from src.state_replay_v2 import rebuild_utxo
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



def make_block(height, parent_hash, timestamp, transaction, bits):
    transactions = []
    if height > 0:
        transactions.append(CoinbaseV2(
            network_id=NETWORK_ID,
            height=height,
            miner_address=ADDRESS_A,
            subsidy=block_subsidy(height),
            fees=10,
        ))
    transactions.append(transaction)
    txids = [tx.txid() for tx in transactions]
    header = BlockHeader(
        version=1,
        previous_hash=parent_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=bits,
        nonce=0,
    )
    if not header.mine(bits, max_nonce=1000):
        raise RuntimeError("Nonce valid tidak ditemukan")
    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=tuple(transactions),
    )

def make_signed_spend(outpoint, amount, source_address,
                      private_key, output_amount, recipient):
    transaction = TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[TxOutput(output_amount, recipient)],
    )
    return sign_transaction_v2(
        transaction,
        NETWORK_ID,
        [(amount, source_address)],
        [private_key],
    )


class ChainReorgStateTests(unittest.TestCase):
    def test_winning_branch_gets_its_own_rebuilt_utxo(self):
        easy_bits = TEST_POW_LIMIT_BITS
        # Kedua kandidat harus memakai parameter konsensus yang sama.
        # Cabang B menang karena memiliki lebih banyak chainwork.
        harder_bits = easy_bits

        # Cabang A: satu blok mudah, output ke ADDRESS_B.
        tx_a = make_signed_spend(
            GENESIS_OUTPOINT, 100, ADDRESS_A,
            PRIVATE_KEY_A, 90, ADDRESS_B,
        )
        block_a = make_block(
            0, ZERO_HASH, 100, tx_a, easy_bits
        )
        chain_a = ChainV2(pow_limit_bits=easy_bits)
        chain_a.add_block(block_a, max_timestamp=200)

        # Cabang B: memakai parameter konsensus yang sama,
        # output ke ADDRESS_C, lalu satu blok tambahan.
        tx_b = make_signed_spend(
            GENESIS_OUTPOINT, 100, ADDRESS_A,
            PRIVATE_KEY_A, 80, ADDRESS_C,
        )
        block_b0 = make_block(
            0, ZERO_HASH, 101, tx_b, harder_bits
        )
        tx_b1 = make_signed_spend(
            OutPoint(tx_b.txid(), 0), 80, ADDRESS_C,
            PRIVATE_KEY_C, 70, ADDRESS_B,
        )
        block_b1 = make_block(
            1, block_b0.header.hash_hex(), 102,
            tx_b1, harder_bits,
        )

        chain_b = ChainV2(
            pow_limit_bits=easy_bits,
            initial_bits=harder_bits,
        )
        chain_b.add_block(block_b0, max_timestamp=200)
        chain_b.add_block(block_b1, max_timestamp=200)

        # Pastikan cabang B memang memiliki chainwork lebih tinggi.
        self.assertGreater(chain_b.chainwork(), chain_a.chainwork())

        selected = select_best_chain([chain_a, chain_b])

        self.assertEqual(
            selected.tip().hash_hex(),
            chain_b.tip().hash_hex(),
        )

        rebuilt = rebuild_utxo(
            selected,
            [(GENESIS_OUTPOINT, 100, ADDRESS_A)],
            network_id=NETWORK_ID,
        )

        self.assertIsNone(rebuilt.get(GENESIS_OUTPOINT))
        self.assertIsNone(rebuilt.get(OutPoint(tx_b.txid(), 0)))
        self.assertEqual(len(rebuilt), 2)

        final_output = OutPoint(tx_b1.txid(), 0)
        final_entry = rebuilt.get(final_output)
        self.assertIsNotNone(final_entry)
        self.assertEqual(final_entry.amount, 70)
        self.assertEqual(final_entry.recipient_address, ADDRESS_B)

        # Output unik cabang A tidak boleh terbawa ke state terpilih.
        self.assertIsNone(rebuilt.get(OutPoint(tx_a.txid(), 0)))


if __name__ == "__main__":
    unittest.main()
