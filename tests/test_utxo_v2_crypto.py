import pytest

from src.crypto_v2 import (
    address_from_public_key,
    public_key_from_private_key,
    sign_transaction_v2,
)
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2
from src.utxo_v2 import UTXOSet


MAINNET = "kopi-mainnet-1"
TESTNET = "kopi-testnet-1"

# Kunci deterministik khusus pengujian, bukan untuk menyimpan aset sungguhan.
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


def make_utxo():
    utxos = UTXOSet()
    utxos.add_genesis_output(
        GENESIS_OUTPOINT,
        100,
        ADDRESS_A,
    )
    return utxos


def make_transaction(outpoint, amount, recipient):
    return TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[
            TxOutput(
                amount=amount,
                recipient_address=recipient,
            )
        ],
    )


def test_native_signature_accepts_valid_transaction():
    utxos = make_utxo()

    tx = make_transaction(
        GENESIS_OUTPOINT,
        80,
        ADDRESS_B,
    )
    signed_tx = sign_transaction_v2(
        tx,
        MAINNET,
        [(100, ADDRESS_A)],
        [PRIVATE_KEY_A],
    )

    fee = utxos.apply_transaction(
        signed_tx,
        network_id=MAINNET,
    )

    assert fee == 20
    assert utxos.get(GENESIS_OUTPOINT) is None
    assert len(utxos) == 1

    received = utxos.get(OutPoint(signed_tx.txid(), 0))
    assert received is not None
    assert received.amount == 80
    assert received.recipient_address == ADDRESS_B


def test_native_signature_rejects_tampered_output_without_state_change():
    utxos = make_utxo()
    before = utxos.get(GENESIS_OUTPOINT)

    tx = make_transaction(
        GENESIS_OUTPOINT,
        80,
        ADDRESS_B,
    )
    signed_tx = sign_transaction_v2(
        tx,
        MAINNET,
        [(100, ADDRESS_A)],
        [PRIVATE_KEY_A],
    )

    # Ubah output setelah transaksi ditandatangani.
    signed_tx.outputs[0] = TxOutput(
        amount=79,
        recipient_address=ADDRESS_C,
    )

    with pytest.raises(ValueError):
        utxos.apply_transaction(
            signed_tx,
            network_id=MAINNET,
        )

    assert utxos.get(GENESIS_OUTPOINT) == before
    assert len(utxos) == 1


def test_native_signature_rejects_wrong_network_without_state_change():
    utxos = make_utxo()
    before = utxos.get(GENESIS_OUTPOINT)

    tx = make_transaction(
        GENESIS_OUTPOINT,
        80,
        ADDRESS_B,
    )
    signed_tx = sign_transaction_v2(
        tx,
        MAINNET,
        [(100, ADDRESS_A)],
        [PRIVATE_KEY_A],
    )

    with pytest.raises(ValueError):
        utxos.apply_transaction(
            signed_tx,
            network_id=TESTNET,
        )

    assert utxos.get(GENESIS_OUTPOINT) == before
    assert len(utxos) == 1
