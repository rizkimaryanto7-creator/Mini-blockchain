import pytest

from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.mempool_v2 import MempoolV2
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2

from tests.test_node_v2_atomicity_new import (
    NETWORK,
    KEY_A,
    KEY_B,
    ADDR_A,
    ADDR_B,
    GENESIS,
    make_node,
    make_signed_tx,
)


def test_mempool_accepts_valid_transaction_without_changing_chain_utxo():
    node, utxos = make_node()
    pool = MempoolV2(node)

    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)

    before = utxos._entries.copy()
    assert pool.add_transaction(tx) is True

    assert pool.get(tx.txid()) == tx
    assert pool.txids() == (tx.txid(),)
    assert utxos._entries == before
    assert node.chain.height() == -1


def test_mempool_rejects_duplicate_txid():
    node, _ = make_node()
    pool = MempoolV2(node)

    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)

    assert pool.add_transaction(tx) is True
    assert pool.add_transaction(tx) is False
    assert len(pool) == 1


def test_mempool_rejects_double_spend():
    node, _ = make_node()
    pool = MempoolV2(node)

    tx1 = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)
    tx2 = make_signed_tx(GENESIS, 100, 80, ADDR_B, KEY_A, ADDR_A)

    assert pool.add_transaction(tx1) is True

    with pytest.raises(ValueError):
        pool.add_transaction(tx2)

    assert pool.txids() == (tx1.txid(),)


def test_mempool_rejects_transaction_with_missing_utxo():
    node, _ = make_node()
    pool = MempoolV2(node)

    missing = OutPoint("c" * 64, 0)
    tx = make_signed_tx(missing, 100, 90, ADDR_B, KEY_A, ADDR_A)

    with pytest.raises(ValueError):
        pool.add_transaction(tx)

    assert len(pool) == 0


def test_mempool_supports_child_transaction_from_pending_parent():
    node, _ = make_node()
    pool = MempoolV2(node)

    parent = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)
    assert pool.add_transaction(parent) is True

    child = make_signed_tx(
        OutPoint(parent.txid(), 0),
        90,
        80,
        ADDR_A,
        KEY_B,
        ADDR_B,
    )

    assert pool.add_transaction(child) is True
    assert len(pool) == 2


def test_mempool_remove_and_clear():
    node, _ = make_node()
    pool = MempoolV2(node)

    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)
    pool.add_transaction(tx)

    assert pool.remove(tx.txid()) is True
    assert pool.remove(tx.txid()) is False

    pool.add_transaction(tx)
    pool.clear()

    assert len(pool) == 0
    assert pool.txids() == ()


def test_node_removes_confirmed_transaction_from_mempool():
    from tests.test_node_v2_atomicity_new import make_block

    node, _ = make_node()
    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)

    assert node.mempool.add_transaction(tx) is True
    assert len(node.mempool) == 1

    block = make_block(0, "00" * 32, 100, tx)
    node.accept_block(block, max_timestamp=100)

    assert len(node.mempool) == 0
    assert node.mempool.get(tx.txid()) is None


def test_mempool_rejects_transaction_with_invalid_signature():
    node, _ = make_node()
    pool = MempoolV2(node)

    forged_tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )

    # Rusak signature setelah transaksi ditandatangani dengan benar.
    forged_tx.inputs[0].signature_hex = "00" * 64

    with pytest.raises(ValueError):
        pool.add_transaction(forged_tx)

    assert len(pool) == 0
    assert pool.txids() == ()
