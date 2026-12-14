import pytest

from src.chain_v2 import ChainV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.block_v2 import BlockV2
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.transaction_v2 import (
    OutPoint,
    TxInput,
    TxOutput,
    TransactionV2,
)
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy
from src.chain_reorg_manager_v2_new import prepare_reorganization


NETWORK_ID = "kopi-mainnet-1"
KEY_A = "01".zfill(64)
KEY_B = "02".zfill(64)
KEY_C = "03".zfill(64)

ADDR_A = address_from_public_key(public_key_from_private_key(KEY_A))
ADDR_B = address_from_public_key(public_key_from_private_key(KEY_B))
ADDR_C = address_from_public_key(public_key_from_private_key(KEY_C))

GENESIS = OutPoint("00" * 32, 0)


def signed_spend(outpoint, amount, source, private_key, destination, output_amount):
    tx = TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[TxOutput(output_amount, destination)],
    )
    return sign_transaction_v2(
        tx,
        NETWORK_ID,
        [(amount, source)],
        [private_key],
    )


def make_block(height, previous_hash, timestamp, tx):
    transactions = [tx]

    if height > 0:
        # Biaya transaksi dihitung dari input dikurangi output.
        # Helper tes ini menggunakan satu input dan satu output.
        input_amount = sum(
            item[0] for item in getattr(tx, "_test_input_amounts", [])
        )
        if not input_amount:
            # Nilai input transaksi sudah diketahui dari fixture ini:
            # block height 1 memakai input 90; height 2 memakai input 80.
            input_amount = 90 if height == 1 else 80

        output_amount = sum(output.amount for output in tx.outputs)
        fees = input_amount - output_amount
        if fees < 0:
            raise ValueError("Fixture tes menghasilkan fee negatif")

        coinbase = CoinbaseV2(
            network_id=NETWORK_ID,
            height=height,
            miner_address=ADDR_A,
            subsidy=block_subsidy(height),
            fees=fees,
        )
        transactions = [coinbase, tx]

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
        raise RuntimeError("Gagal menambang blok tes")

    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=tuple(transactions),
    )


def make_chain(blocks):
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    for block in blocks:
        chain.add_block(block, max_timestamp=block.header.timestamp)
    return chain


def make_branches():
    tx0 = signed_spend(GENESIS, 100, ADDR_A, KEY_A, ADDR_B, 90)
    block0 = make_block(0, "00" * 32, 100, tx0)

    tx_a1 = signed_spend(
        OutPoint(tx0.txid(), 0), 90, ADDR_B, KEY_B, ADDR_A, 80
    )
    block_a1 = make_block(1, block0.header.hash_hex(), 101, tx_a1)

    tx_b1 = signed_spend(
        OutPoint(tx0.txid(), 0), 90, ADDR_B, KEY_B, ADDR_C, 80
    )
    block_b1 = make_block(1, block0.header.hash_hex(), 101, tx_b1)

    tx_b2 = signed_spend(
        OutPoint(tx_b1.txid(), 0), 80, ADDR_C, KEY_C, ADDR_B, 70
    )
    block_b2 = make_block(2, block_b1.header.hash_hex(), 102, tx_b2)

    chain_a = make_chain([block0, block_a1])
    chain_b = make_chain([block0, block_b1, block_b2])

    return chain_a, chain_b, tx_a1, tx_b2


def test_reorg_manager_selects_best_chain_and_rebuilds_utxo():
    chain_a, chain_b, tx_a1, tx_b2 = make_branches()

    winner, rebuilt = prepare_reorganization(
        [chain_a, chain_b],
        [(GENESIS, 100, ADDR_A)],
        network_id=NETWORK_ID,
    )

    assert winner.tip().hash_hex() == chain_b.tip().hash_hex()
    assert chain_b.chainwork() > chain_a.chainwork()

    # Coinbase dari blok 1 dan 2 tetap menjadi UTXO yang valid.
    assert len(rebuilt) == 3
    final_output = rebuilt.get(OutPoint(tx_b2.txid(), 0))
    assert final_output is not None
    assert final_output.amount == 70
    assert final_output.recipient_address == ADDR_B

    assert rebuilt.get(OutPoint(tx_a1.txid(), 0)) is None


def test_reorg_manager_rejects_invalid_candidate():
    chain_a, chain_b, _, _ = make_branches()

    invalid = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )

    with pytest.raises(ValueError):
        prepare_reorganization(
            [chain_a, invalid, chain_b],
            [(GENESIS, 100, ADDR_A)],
            network_id=NETWORK_ID,
        )


def test_reorg_manager_rejects_invalid_genesis_without_mutating_candidates():
    chain_a, chain_b, _, _ = make_branches()
    before_a = [block.header.hash_hex() for block in chain_a.blocks]
    before_b = [block.header.hash_hex() for block in chain_b.blocks]

    with pytest.raises(ValueError):
        prepare_reorganization(
            [chain_a, chain_b],
            [("not-an-outpoint", 100, ADDR_A)],
            network_id=NETWORK_ID,
        )

    assert [block.header.hash_hex() for block in chain_a.blocks] == before_a
    assert [block.header.hash_hex() for block in chain_b.blocks] == before_b
