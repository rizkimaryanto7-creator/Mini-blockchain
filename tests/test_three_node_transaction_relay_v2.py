import socket
import time

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.crypto_v2 import (
    public_key_from_private_key,
    address_from_public_key,
    sign_transaction_v2,
)
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2
from src.transaction_v2 import (
    OutPoint,
    TxInput,
    TxOutput,
    TransactionV2,
)
from src.utxo_v2 import UTXOSet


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
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(port, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(
                ("127.0.0.1", port), timeout=0.2
            ):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"Server port {port} tidak siap")


def make_node():
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    utxos = UTXOSet()
    utxos.add_genesis_output(GENESIS, 100, ADDR_A)
    return NodeV2(chain, utxos, network_id=NETWORK)


def make_signed_tx():
    tx = TransactionV2(
        inputs=[TxInput(outpoint=GENESIS)],
        outputs=[
            TxOutput(amount=90, recipient_address=ADDR_B)
        ],
    )
    return sign_transaction_v2(
        tx,
        NETWORK,
        [(100, ADDR_A)],
        [KEY_A],
    )


def test_three_node_automatic_transaction_relay():
    nodes = (make_node(), make_node(), make_node())
    names = ("node-a", "node-b", "node-c")
    ports = (free_port(), free_port(), free_port())

    servers = [
        P2PServerV2(
            node,
            peer_id=name,
            host="127.0.0.1",
            port=port,
            timeout=5,
        )
        for node, name, port in zip(nodes, names, ports)
    ]

    try:
        for server in servers:
            server.start()

        for port in ports:
            wait_for_server(port)

        # Ring A -> B -> C -> A.
        servers[0].connect_peer("127.0.0.1", ports[1])
        servers[1].connect_peer("127.0.0.1", ports[2])
        servers[2].connect_peer("127.0.0.1", ports[0])

        tx = make_signed_tx()
        txid = tx.txid()

        # Node A memasukkan transaksi dan menyiarkan inventory.
        assert servers[0].submit_transaction(tx)

        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if all(node.mempool.get(txid) is not None for node in nodes):
                break
            time.sleep(0.1)

        for name, node in zip(names, nodes):
            received = node.mempool.get(txid)
            assert received is not None, (
                f"{name} belum menerima transaksi {txid}"
            )
            assert received.txid() == txid
            print(f"{name}: transaction={received.txid()}")

        print("TRANSACTION RELAY: PASS")
        print("Three-node automatic propagation: PASS")

    finally:
        for server in reversed(servers):
            server.close()


if __name__ == "__main__":
    test_three_node_automatic_transaction_relay()
