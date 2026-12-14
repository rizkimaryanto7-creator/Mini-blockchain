import pytest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.node_v2 import NodeV2
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2
from src.utxo_v2 import UTXOSet


NETWORK = "kopi-mainnet-1"
KEY_A = "01".zfill(64)
KEY_B = "02".zfill(64)
ADDR_A = address_from_public_key(public_key_from_private_key(KEY_A))
ADDR_B = address_from_public_key(public_key_from_private_key(KEY_B))
GENESIS = OutPoint("b" * 64, 0)


def make_signed_tx(
    outpoint, input_amount, output_amount,
    destination, private_key, source_address
):
    tx = TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[
            TxOutput(
                amount=output_amount,
                recipient_address=destination,
            )
        ],
    )
    return sign_transaction_v2(
        tx,
        NETWORK,
        [(input_amount, source_address)],
        [private_key],
    )


def make_block(height, previous_hash, timestamp, tx):
    txids = [tx.txid()]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    header.mine(TEST_POW_LIMIT_BITS, max_nonce=100000)
    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=(tx,),
    )


def make_node():
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    utxos = UTXOSet()
    utxos.add_genesis_output(GENESIS, 100, ADDR_A)
    node = NodeV2(chain, utxos, network_id=NETWORK)
    return node, utxos


def test_node_accepts_valid_block_and_updates_both_states():
    node, utxos = make_node()
    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)
    block = make_block(0, "00" * 32, 100, tx)

    fees = node.accept_block(block, max_timestamp=100)

    assert fees == 10
    assert node.chain.height() == 0
    assert node.chain.tip().hash_hex() == block.header.hash_hex()
    assert utxos.get(GENESIS) is None

    output = utxos.get(OutPoint(tx.txid(), 0))
    assert output is not None
    assert output.amount == 90
    assert output.recipient_address == ADDR_B


def test_node_rejects_invalid_transaction_without_changing_state():
    node, utxos = make_node()

    # Outpoint ini tidak ada di UTXO awal.
    missing = OutPoint("c" * 64, 0)
    tx = make_signed_tx(missing, 100, 90, ADDR_B, KEY_A, ADDR_A)
    block = make_block(0, "00" * 32, 100, tx)

    before_entry = utxos.get(GENESIS)
    before_entries = utxos._entries.copy()

    with pytest.raises(ValueError):
        node.accept_block(block, max_timestamp=100)

    assert node.chain.height() == -1
    assert node.chain.tip() is None
    assert utxos.get(GENESIS) == before_entry
    assert utxos._entries == before_entries
    assert utxos.get(OutPoint(tx.txid(), 0)) is None
