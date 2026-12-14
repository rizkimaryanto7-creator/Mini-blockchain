import pytest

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
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2
from src.utxo_v2 import UTXOSet


NETWORK = "kopi-mainnet-1"
KEY_A = "01".zfill(64)
KEY_B = "02".zfill(64)

ADDR_A = address_from_public_key(public_key_from_private_key(KEY_A))
ADDR_B = address_from_public_key(public_key_from_private_key(KEY_B))
GENESIS = OutPoint("c" * 64, 0)


def make_signed_transaction():
    utxos_amount = 100
    tx = TransactionV2(
        inputs=[TxInput(GENESIS)],
        outputs=[TxOutput(80, ADDR_B)],
    )
    return sign_transaction_v2(
        tx,
        NETWORK,
        [(utxos_amount, ADDR_A)],
        [KEY_A],
    )


def make_block(transactions):
    txids = [tx.txid() for tx in transactions]
    header = BlockHeader(
        version=1,
        previous_hash="00" * 32,
        merkle_root_hash=merkle_root(txids),
        timestamp=100,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )

    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100):
        raise AssertionError("Mining blok tes gagal")

    return BlockV2(
        height=0,
        header=header,
        txids=txids,
        transactions=tuple(transactions),
    )


def make_utxos():
    utxos = UTXOSet()
    utxos.add_genesis_output(GENESIS, 100, ADDR_A)
    return utxos


def test_block_native_crypto_accepts_valid_transaction():
    utxos = make_utxos()
    tx = make_signed_transaction()
    block = make_block([tx])

    fees = block.validate_and_apply(
        utxos,
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        network_id=NETWORK,
        expected_height=0,
        max_timestamp=200,
    )

    assert fees == 20
    assert utxos.get(GENESIS) is None

    received = utxos.get(OutPoint(tx.txid(), 0))
    assert received is not None
    assert received.amount == 80
    assert received.recipient_address == ADDR_B


def test_block_native_crypto_rejects_invalid_signature_atomically():
    utxos = make_utxos()
    before = utxos.get(GENESIS)

    tx = make_signed_transaction()

    # Rusak signature, lalu bangun ulang Merkle root dan PoW
    # supaya yang diuji adalah validasi signature, bukan Merkle.
    tx.inputs[0].signature_hex = "00"
    block = make_block([tx])

    with pytest.raises(ValueError):
        block.validate_and_apply(
            utxos,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
            network_id=NETWORK,
            expected_height=0,
            max_timestamp=200,
        )

    assert utxos.get(GENESIS) == before
    assert len(utxos) == 1


def test_block_rejects_tampered_transaction_before_utxo_change():
    utxos = make_utxos()
    before = utxos.get(GENESIS)

    tx = make_signed_transaction()
    block = make_block([tx])

    # Transaksi berubah setelah TXID, Merkle root, dan PoW dibuat.
    tx.outputs[0] = TxOutput(79, ADDR_B)

    with pytest.raises(ValueError):
        block.validate_and_apply(
            utxos,
            pow_limit_bits=TEST_POW_LIMIT_BITS,
            network_id=NETWORK,
            expected_height=0,
            max_timestamp=200,
        )

    assert utxos.get(GENESIS) == before
    assert len(utxos) == 1
