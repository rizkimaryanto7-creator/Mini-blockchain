import pytest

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
KEY_C = "03".zfill(64)

ADDR_A = address_from_public_key(public_key_from_private_key(KEY_A))
ADDR_B = address_from_public_key(public_key_from_private_key(KEY_B))
ADDR_C = address_from_public_key(public_key_from_private_key(KEY_C))

GENESIS = OutPoint("b" * 64, 0)


def new_tx(outpoint, amount, address):
    return TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[TxOutput(amount=amount, recipient_address=address)],
    )


def setup_chain():
    utxos = UTXOSet()
    utxos.add_genesis_output(GENESIS, 100, ADDR_A)

    tx1 = sign_transaction_v2(
        new_tx(GENESIS, 80, ADDR_B),
        NETWORK,
        [(100, ADDR_A)],
        [KEY_A],
    )

    tx2 = sign_transaction_v2(
        new_tx(OutPoint(tx1.txid(), 0), 60, ADDR_C),
        NETWORK,
        [(80, ADDR_B)],
        [KEY_B],
    )

    return utxos, tx1, tx2


def test_native_atomic_batch_accepts_chained_transactions():
    utxos, tx1, tx2 = setup_chain()

    fees = utxos.apply_transactions_atomically(
        [tx1, tx2],
        network_id=NETWORK,
    )

    assert fees == 40
    assert utxos.get(GENESIS) is None
    assert utxos.get(OutPoint(tx1.txid(), 0)) is None

    final_output = utxos.get(OutPoint(tx2.txid(), 0))
    assert final_output is not None
    assert final_output.amount == 60
    assert final_output.recipient_address == ADDR_C
    assert len(utxos) == 1


def test_native_atomic_batch_rolls_back_if_second_transaction_fails():
    utxos, tx1, tx2 = setup_chain()
    before = utxos.get(GENESIS)

    # Rusak tanda tangan transaksi kedua setelah ditandatangani.
    tx2.inputs[0].signature_hex = "00"

    with pytest.raises(ValueError):
        utxos.apply_transactions_atomically(
            [tx1, tx2],
            network_id=NETWORK,
        )

    # Tidak boleh ada perubahan dari transaksi pertama.
    assert utxos.get(GENESIS) == before
    assert utxos.get(OutPoint(tx1.txid(), 0)) is None
    assert len(utxos) == 1
