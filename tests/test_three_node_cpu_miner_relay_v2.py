import socket
import time

from src.chain_v2 import ChainV2
from src.miner_v2 import CPUMinerV2
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.transaction_v2 import OutPoint


NETWORK = "kopi-testnet-1"
MAX_MONEY = 21_000_000 * 100_000_000
GENESIS_FILE = "data/kopi-testnet-genesis-v2/chain-genesis-v2.json"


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


def make_config():
    return GenesisConfig(
        network_id=NETWORK,
        timestamp=1_760_000_000,
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
        max_money=MAX_MONEY,
        allocations=(
            GenesisAllocation(
                "kopi-testnet-faucet",
                1_000_000 * 100_000_000,
            ),
        ),
    )


def make_node(genesis_chain, config):
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )
    chain.blocks = list(genesis_chain.blocks)

    utxo = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=NETWORK,
        max_money=config.max_money,
        genesis_config=config,
    )

    return NodeV2(chain, utxo, network_id=NETWORK)


def test_three_node_cpu_miner_block_relay():
    config = make_config()
    genesis_chain = load_chain(GENESIS_FILE)

    assert genesis_chain.height() == 0

    nodes = tuple(
        make_node(genesis_chain, config)
        for _ in range(3)
    )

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

        # Ring P2P: A -> B -> C -> A.
        servers[0].connect_peer("127.0.0.1", ports[1])
        servers[1].connect_peer("127.0.0.1", ports[2])
        servers[2].connect_peer("127.0.0.1", ports[0])

        # Mining dilakukan oleh CPU Miner V2 di Node A.
        miner = CPUMinerV2(
            nodes[0],
            "kopi-testnet-miner",
            server=servers[0],
        )

        block = miner.mine_once(max_nonce=100_000)

        assert block.height == 1
        assert len(block.transactions) == 1
        assert block.transactions[0].payout == block.transactions[0].subsidy

        # Tunggu sampai blok diterima ketiga node.
        deadline = time.monotonic() + 10

        while time.monotonic() < deadline:
            if all(node.chain.height() == 1 for node in nodes):
                break
            time.sleep(0.1)

        assert all(
            node.chain.height() == 1 for node in nodes
        ), "Blok hasil mining tidak sampai ke seluruh node."

        expected_hash = nodes[0].chain.tip().hash_hex()
        expected_entries = nodes[0].utxo_set._entries.copy()
        expected_supply = nodes[0].utxo_set.issued_supply
        expected_work = nodes[0].chain.chainwork()

        for name, node in zip(names, nodes):
            assert node.chain.tip().hash_hex() == expected_hash
            assert node.chain.chainwork() == expected_work
            assert node.utxo_set._entries == expected_entries
            assert node.utxo_set.issued_supply == expected_supply

            print(
                f"{name}: height={node.chain.height()} "
                f"tip={node.chain.tip().hash_hex()}"
            )

        reward = nodes[0].utxo_set.get(
            OutPoint(block.transactions[0].txid(), 0)
        )

        assert reward is not None
        assert reward.is_coinbase is True
        assert reward.created_height == 1

        print("CPU MINER + THREE NODE RELAY: PASSED")

    finally:
        for server in reversed(servers):
            server.close()


if __name__ == "__main__":
    test_three_node_cpu_miner_block_relay()
