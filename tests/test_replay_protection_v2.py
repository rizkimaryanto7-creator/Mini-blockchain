import pytest

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
    verify_transaction_input_v2,
)
from src.node_v2 import NodeV2
from src.transaction_v2 import (
    OutPoint,
    TxInput,
    TxOutput,
    TransactionV2,
)
from src.utxo_v2 import UTXOSet


MAINNET = "kopi-mainnet-1"
TESTNET = "kopi-testnet-1"

KEY_A = "01".zfill(64)
KEY_B = "02".zfill(64)

ADDR_A = address_from_public_key(
    public_key_from_private_key(KEY_A)
)
ADDR_B = address_from_public_key(
    public_key_from_private_key(KEY_B)
)

GENESIS = OutPoint("b" * 64, 0)


def make_node(network_id):
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )

    utxos = UTXOSet()
    utxos.add_genesis_output(GENESIS, 100, ADDR_A)

    return NodeV2(
        chain,
        utxos,
        network_id=network_id,
    )


def make_signed_tx(network_id):
    tx = TransactionV2(
        inputs=[
            TxInput(outpoint=GENESIS),
        ],
        outputs=[
            TxOutput(
                amount=90,
                recipient_address=ADDR_B,
            )
        ],
    )

    return sign_transaction_v2(
        tx,
        network_id,
        [(100, ADDR_A)],
        [KEY_A],
    )


@pytest.mark.parametrize(
    "network_id",
    [MAINNET, TESTNET],
)
def test_transaction_accepted_on_its_own_network(network_id):
    node = make_node(network_id)
    tx = make_signed_tx(network_id)

    assert node.mempool.add_transaction(tx) is True
    assert node.mempool.get(tx.txid()) is not None


@pytest.mark.parametrize(
    "signing_network,node_network",
    [
        (TESTNET, MAINNET),
        (MAINNET, TESTNET),
    ],
)
def test_transaction_rejected_on_different_network(
    signing_network,
    node_network,
):
    node = make_node(node_network)
    tx = make_signed_tx(signing_network)

    with pytest.raises(ValueError):
        node.mempool.add_transaction(tx)

    assert node.mempool.get(tx.txid()) is None
    assert len(node.mempool) == 0


@pytest.mark.parametrize(
    "signing_network,verification_network",
    [
        (TESTNET, MAINNET),
        (MAINNET, TESTNET),
    ],
)
def test_signature_fails_on_different_network(
    signing_network,
    verification_network,
):
    tx = make_signed_tx(signing_network)

    assert verify_transaction_input_v2(
        tx,
        signing_network,
        0,
        100,
        ADDR_A,
    ) is True

    assert verify_transaction_input_v2(
        tx,
        verification_network,
        0,
        100,
        ADDR_A,
    ) is False


def test_network_id_must_be_recognized():
    tx = TransactionV2(
        inputs=[TxInput(outpoint=GENESIS)],
        outputs=[
            TxOutput(amount=90, recipient_address=ADDR_B),
        ],
    )

    with pytest.raises(ValueError, match="Network ID"):
        sign_transaction_v2(
            tx,
            "kopi-unknown-1",
            [(100, ADDR_A)],
            [KEY_A],
        )
