import pytest

from src.coinbase_v2 import CoinbaseV2
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2
from src.utxo_v2 import UTXOSet, UTXOEntry


NETWORK = "kopi-mainnet-1"
PRIVATE_KEY = "01".zfill(64)

PUBLIC_KEY = public_key_from_private_key(PRIVATE_KEY)
ADDRESS = address_from_public_key(PUBLIC_KEY)

COINBASE_HEIGHT = 1
COINBASE_AMOUNT = block_subsidy(COINBASE_HEIGHT)


def make_coinbase_utxos():
    utxos = UTXOSet()

    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=COINBASE_HEIGHT,
        miner_address=ADDRESS,
        subsidy=COINBASE_AMOUNT,
        fees=0,
    )

    utxos.apply_block_atomically(
        coinbase=coinbase,
        transactions=[],
        block_height=COINBASE_HEIGHT,
        expected_network_id=NETWORK,
    )

    outpoint = OutPoint(coinbase.txid(), 0)

    return utxos, outpoint


def make_signed_spend(outpoint):
    tx = TransactionV2(
        inputs=[TxInput(outpoint=outpoint)],
        outputs=[
            TxOutput(
                amount=COINBASE_AMOUNT - 1,
                recipient_address=ADDRESS,
            )
        ],
    )

    return sign_transaction_v2(
        tx,
        NETWORK,
        [(COINBASE_AMOUNT, ADDRESS)],
        [PRIVATE_KEY],
    )


def test_coinbase_cannot_be_spent_at_block_100():
    utxos, outpoint = make_coinbase_utxos()
    tx = make_signed_spend(outpoint)

    before = utxos._entries.copy()

    with pytest.raises(ValueError, match="belum matang"):
        utxos.apply_transaction(
            tx,
            network_id=NETWORK,
            block_height=100,
        )

    assert utxos._entries == before
    assert utxos.get(outpoint) is not None


def test_coinbase_can_be_spent_at_block_101():
    utxos, outpoint = make_coinbase_utxos()
    tx = make_signed_spend(outpoint)

    fee = utxos.apply_transaction(
        tx,
        network_id=NETWORK,
        block_height=101,
    )

    assert fee == 1
    assert utxos.get(outpoint) is None
    assert utxos.get(OutPoint(tx.txid(), 0)) is not None


def test_coinbase_spend_requires_block_height():
    utxos, outpoint = make_coinbase_utxos()
    tx = make_signed_spend(outpoint)

    with pytest.raises(ValueError, match="block_height wajib"):
        utxos.apply_transaction(
            tx,
            network_id=NETWORK,
        )

    assert utxos.get(outpoint) is not None


def test_immature_coinbase_batch_failure_rolls_back():
    utxos, outpoint = make_coinbase_utxos()
    tx = make_signed_spend(outpoint)

    before = utxos._entries.copy()

    with pytest.raises(ValueError, match="belum matang"):
        utxos.apply_transactions_atomically(
            [tx],
            network_id=NETWORK,
            block_height=100,
        )

    assert utxos._entries == before
    assert utxos.get(outpoint) is not None


def test_genesis_utxo_does_not_require_coinbase_maturity():
    utxos = UTXOSet()
    genesis_outpoint = OutPoint("a" * 64, 0)

    utxos.add_genesis_output(
        genesis_outpoint,
        COINBASE_AMOUNT,
        ADDRESS,
    )

    tx = make_signed_spend(genesis_outpoint)

    fee = utxos.apply_transaction(
        tx,
        network_id=NETWORK,
    )

    assert fee == 1
    assert utxos.get(genesis_outpoint) is None


def test_coinbase_metadata_rejects_invalid_height():
    with pytest.raises(ValueError):
        UTXOEntry(
            amount=100,
            recipient_address=ADDRESS,
            is_coinbase=True,
            created_height=0,
        )


def test_normal_utxo_rejects_coinbase_height_metadata():
    with pytest.raises(ValueError):
        UTXOEntry(
            amount=100,
            recipient_address=ADDRESS,
            is_coinbase=False,
            created_height=1,
        )
