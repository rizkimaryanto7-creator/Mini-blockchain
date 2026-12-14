import socket
import time

from src.miner_v2 import CPUMinerV2
from src.p2p_server_v2 import P2PServerV2
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint

from test_node_v2_atomicity_new import (
    make_node,
    make_block,
    make_signed_tx,
    GENESIS,
    KEY_A,
    KEY_B,
    ADDR_A,
    ADDR_B,
)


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


def test_three_node_transaction_to_mining_and_relay():
    # Tiga node dimulai dengan genesis UTXO yang identik.
    nodes = tuple(make_node()[0] for _ in range(3))

    names = ("node-a", "node-b", "node-c")
    ports = tuple(free_port() for _ in range(3))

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

        # Genesis block identik diterapkan pada ketiga node.
        genesis_tx = make_signed_tx(
            GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
        )
        genesis_block = make_block(
            0, "00" * 32, 100, genesis_tx
        )

        for node in nodes:
            node.accept_block(genesis_block, max_timestamp=100)

        genesis_hash = nodes[0].chain.tip().hash_hex()

        assert all(
            node.chain.tip().hash_hex() == genesis_hash
            for node in nodes
        )

        # Hubungkan jaringan ring A -> B -> C -> A.
        servers[0].connect_peer("127.0.0.1", ports[1])
        servers[1].connect_peer("127.0.0.1", ports[2])
        servers[2].connect_peer("127.0.0.1", ports[0])

        # Transaksi B -> A, fee sebesar 10.
        pending_tx = make_signed_tx(
            OutPoint(genesis_tx.txid(), 0),
            90,
            80,
            ADDR_A,
            KEY_B,
            ADDR_B,
        )
        txid = pending_tx.txid()

        # Kirim transaksi dari Node B.
        assert servers[1].submit_transaction(pending_tx) is True

        # Pastikan transaksi tiba di mempool ketiga node.
        deadline = time.monotonic() + 10

        while time.monotonic() < deadline:
            if all(
                node.mempool.get(txid) is not None
                for node in nodes
            ):
                break
            time.sleep(0.1)

        assert all(
            node.mempool.get(txid) is not None
            for node in nodes
        ), "Transaksi tidak tersebar ke semua mempool."

        print("TRANSACTION RELAY: PASSED")

        # Node A menambang transaksi yang diterima.
        miner = CPUMinerV2(
            nodes[0],
            ADDR_A,
            server=servers[0],
        )

        block = miner.mine_once(max_nonce=100_000)
        coinbase = block.transactions[0]

        assert block.height == 1
        assert txid in block.txids
        assert coinbase.fees == 10
        assert coinbase.subsidy == block_subsidy(1)
        assert coinbase.payout == block_subsidy(1) + 10

        # Tunggu sampai blok diterima semua node.
        deadline = time.monotonic() + 10

        while time.monotonic() < deadline:
            if all(node.chain.height() == 1 for node in nodes):
                break
            time.sleep(0.1)

        assert all(
            node.chain.height() == 1 for node in nodes
        ), "Blok mining tidak sampai ke semua node."

        # Verifikasi konsistensi chain dan UTXO.
        expected_hash = nodes[0].chain.tip().hash_hex()
        expected_entries = nodes[0].utxo_set._entries.copy()
        expected_supply = nodes[0].utxo_set.issued_supply
        expected_work = nodes[0].chain.chainwork()

        for name, node in zip(names, nodes):
            assert node.chain.tip().hash_hex() == expected_hash
            assert node.chain.chainwork() == expected_work
            assert node.utxo_set._entries == expected_entries
            assert node.utxo_set.issued_supply == expected_supply

            # Transaksi terkonfirmasi harus hilang dari mempool.
            assert node.mempool.get(txid) is None
            assert len(node.mempool) == 0

            print(
                f"{name}: height={node.chain.height()} "
                f"tip={node.chain.tip().hash_hex()}"
            )

        # Periksa output transaksi.
        payment = OutPoint(txid, 0)

        for node in nodes:
            output = node.utxo_set.get(payment)
            assert output is not None
            assert output.amount == 80
            assert output.recipient_address == ADDR_A

        # Periksa reward Coinbase dan maturity.
        reward_point = OutPoint(coinbase.txid(), 0)

        for node in nodes:
            reward = node.utxo_set.get(reward_point)
            assert reward is not None
            assert reward.amount == coinbase.payout
            assert reward.is_coinbase is True
            assert reward.created_height == 1

        print("TRANSACTION -> MINING -> P2P RELAY: PASSED")
        print("THREE NODE UTXO CONSISTENCY: PASSED")

    finally:
        for server in reversed(servers):
            server.close()


if __name__ == "__main__":
    test_three_node_transaction_to_mining_and_relay()
