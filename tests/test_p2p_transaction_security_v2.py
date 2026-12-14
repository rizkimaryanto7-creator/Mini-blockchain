import socket
import time

import pytest

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2
from src.peer_transport_v2 import PeerTransport
from src.transaction_v2 import (
    OutPoint,
    TxInput,
    TxOutput,
    TransactionV2,
)
from src.utxo_v2 import UTXOSet
from src.wire_format_v2 import transaction_to_wire


NETWORK = "kopi-mainnet-1"
KEY_A = "01".zfill(64)
ADDR_A = address_from_public_key(
    public_key_from_private_key(KEY_A)
)
ADDR_B = address_from_public_key(
    public_key_from_private_key("02".zfill(64))
)
GENESIS = OutPoint("b" * 64, 0)


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_node():
    chain = ChainV2(TEST_POW_LIMIT_BITS)
    utxos = UTXOSet()
    utxos.add_genesis_output(GENESIS, 100, ADDR_A)
    return NodeV2(chain, utxos, network_id=NETWORK)


def make_signed_tx(amount=90):
    tx = TransactionV2(
        inputs=[TxInput(outpoint=GENESIS)],
        outputs=[
            TxOutput(
                amount=amount,
                recipient_address=ADDR_B,
            )
        ],
    )
    return sign_transaction_v2(
        tx,
        NETWORK,
        [(100, ADDR_A)],
        [KEY_A],
    )


@pytest.fixture
def p2p_peer():
    node = make_node()
    port = free_port()

    server = P2PServerV2(
        node,
        peer_id="security-server",
        host="127.0.0.1",
        port=port,
        timeout=5,
    )

    server.start()
    transport = None

    try:
        deadline = time.monotonic() + 5

        while time.monotonic() < deadline:
            try:
                sock = socket.create_connection(
                    ("127.0.0.1", port),
                    timeout=2,
                )
                transport = PeerTransport(sock, timeout=5)
                break
            except OSError:
                time.sleep(0.05)

        if transport is None:
            pytest.fail("P2P server tidak berhasil menerima koneksi")

        transport.send({
            "version": 1,
            "type": "hello",
            "peer_id": "malicious-test-peer",
            "network_id": NETWORK,
            "height": 0,
        })

        response = transport.receive()
        assert response["type"] == "hello"

        yield node, transport

    finally:
        if transport is not None:
            transport.close()
        server.close()


def deliver_transaction(transport, txid, payload_tx, expect_response=True):
    transport.send({
        "version": 1,
        "type": "inventory",
        "items": [
            {
                "kind": "transaction",
                "hash": txid,
            }
        ],
    })

    ack = transport.receive()
    assert ack["type"] == "inventory_ack"

    request = transport.receive()
    assert request["type"] == "get_data"
    assert request["kind"] == "transaction"
    assert request["item_hash"] == txid

    transport.send({
        "version": 1,
        "type": "transaction",
        "txid": txid,
        "payload": transaction_to_wire(payload_tx),
    })

    if expect_response:
        return transport.receive()

    return None


def wait_for_mempool(node, txid, expected=True, timeout=3):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        found = node.mempool.get(txid) is not None

        if found == expected:
            return True

        time.sleep(0.05)

    return (node.mempool.get(txid) is not None) == expected


def test_p2p_rejects_invalid_signature_from_peer(p2p_peer):
    node, transport = p2p_peer

    tx = make_signed_tx()
    tx.inputs[0].signature_hex = "00" * 64
    txid = tx.txid()

    response = deliver_transaction(transport, txid, tx)

    assert response["type"] == "reject"
    assert response["code"] == "INVALID_TRANSACTION"

    assert node.mempool.get(txid) is None
    assert len(node.mempool) == 0

    print("INVALID SIGNATURE: REJECTED")


def test_p2p_rejects_txid_payload_mismatch(p2p_peer):
    node, transport = p2p_peer

    announced_tx = make_signed_tx(90)
    different_payload_tx = make_signed_tx(80)

    announced_txid = announced_tx.txid()

    assert announced_txid != different_payload_tx.txid()

    response = deliver_transaction(
        transport,
        announced_txid,
        different_payload_tx,
    )

    assert response["type"] == "reject"
    assert response["code"] == "INVALID_TRANSACTION"

    assert node.mempool.get(announced_txid) is None
    assert node.mempool.get(different_payload_tx.txid()) is None
    assert len(node.mempool) == 0

    print("TXID PAYLOAD MISMATCH: REJECTED")


def test_p2p_rejects_double_spend_from_peer(p2p_peer):
    node, transport = p2p_peer

    first_tx = make_signed_tx(90)
    second_tx = make_signed_tx(80)

    first_txid = first_tx.txid()
    second_txid = second_tx.txid()

    first_response = deliver_transaction(
        transport,
        first_txid,
        first_tx,
        expect_response=False,
    )

    assert wait_for_mempool(node, first_txid)

    second_response = deliver_transaction(
        transport,
        second_txid,
        second_tx,
    )

    assert second_response["type"] == "reject"
    assert second_response["code"] == "INVALID_TRANSACTION"

    assert node.mempool.get(first_txid) is not None
    assert node.mempool.get(second_txid) is None
    assert len(node.mempool) == 1

    print("DOUBLE SPEND: REJECTED")


def test_p2p_accepts_valid_tx_after_invalid_peer_payload(p2p_peer):
    node, transport = p2p_peer

    invalid_tx = make_signed_tx(80)
    invalid_tx.inputs[0].signature_hex = "00" * 64

    invalid_txid = invalid_tx.txid()

    invalid_response = deliver_transaction(
        transport,
        invalid_txid,
        invalid_tx,
    )

    assert invalid_response["type"] == "reject"
    assert invalid_response["code"] == "INVALID_TRANSACTION"
    assert node.mempool.get(invalid_txid) is None

    valid_tx = make_signed_tx(90)
    valid_txid = valid_tx.txid()

    valid_response = deliver_transaction(
        transport,
        valid_txid,
        valid_tx,
        expect_response=False,
    )

    assert wait_for_mempool(node, valid_txid)
    assert len(node.mempool) == 1

    print("VALID TRANSACTION AFTER ATTACK: ACCEPTED")
