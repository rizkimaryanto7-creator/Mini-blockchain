import os
import threading
import time
from pathlib import Path

from run_testnet_genesis_v2 import make_config
from src.node_v2 import NodeV2
from src.miner_v2 import CPUMinerV2
from src.wallet import Wallet
from src.p2p_server_v2 import (
    P2PServerV2,
    sync_from_peer,
)
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain, save_chain
from src.strict_json_v2 import strict_json_loads


ROOT = Path(__file__).resolve().parent

GENESIS_DIR = ROOT / "data/kopi-testnet-genesis-v2"
GENESIS_FILE = GENESIS_DIR / "chain-genesis-v2.json"
CONFIG_FILE = GENESIS_DIR / "genesis-config.json"

NODES = [
    ("node-a", 18444),
    ("node-b", 18445),
    ("node-c", 18446),
]

HOST = "127.0.0.1"
PERSIST_INTERVAL = 5


def create_node(name, port, config, genesis_hash):
    """Muat chain, validasi genesis dan replay UTXO sebelum server aktif."""

    data_dir = ROOT / "data/kopi-testnet-v2" / name
    data_dir.mkdir(parents=True, exist_ok=True)

    chain_file = data_dir / "chain.json"

    if not chain_file.exists():
        genesis_chain = load_chain(GENESIS_FILE)
        save_chain(genesis_chain, chain_file)

    chain = load_chain(chain_file)

    if not chain.blocks:
        raise RuntimeError(f"{name}: Chain kosong!")

    if chain.blocks[0].hash_hex() != genesis_hash:
        raise RuntimeError(f"{name}: Genesis berbeda!")

    utxo = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=config.network_id,
        max_money=config.max_money,
        genesis_config=config,
    )

    node = NodeV2(
        chain,
        utxo,
        network_id=config.network_id,
    )

    server = P2PServerV2(
        node,
        peer_id=name,
        host=HOST,
        port=port,
        timeout=10,
    )

    return node, server, chain_file


def connect_with_retry(server, host, port, peer_id):
    """Coba koneksi peer kembali jika koneksi awal gagal."""

    last_error = None

    for attempt in range(20):
        try:
            return server.connect_peer(
                host,
                port,
                timeout=3,
            )
        except (OSError, ConnectionError, ValueError) as exc:
            last_error = exc
            time.sleep(0.5)

    raise RuntimeError(
        f"Gagal terhubung ke {peer_id}: {last_error}"
    )


def persist_node(node, path):
    """Simpan snapshot chain di bawah lock node."""

    with node._lock:
        save_chain(node.chain, path)


def persistence_loop(nodes, stop_event):
    """Simpan chain berkala sampai menerima sinyal berhenti."""

    while not stop_event.wait(PERSIST_INTERVAL):
        for name, node, path in nodes:
            if stop_event.is_set():
                break

            try:
                persist_node(node, path)
            except Exception as exc:
                print(f"[SAVE ERROR] {name}: {exc}")


def load_miner_wallet():
    path = Path("data/kopi-testnet-v2/miner-wallet.key")
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        private_key = path.read_text().strip()
        if not private_key:
            raise RuntimeError("File wallet miner kosong.")
        os.chmod(path, 0o600)
        return Wallet(private_key_hex=private_key, hrp="tkopi")

    wallet = Wallet(hrp="tkopi")
    fd = os.open(
        path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    with os.fdopen(fd, "w") as file:
        file.write(wallet.private_key_hex)

    os.chmod(path, 0o600)
    print("[WALLET] Wallet miner testnet baru dibuat.")
    return wallet


def format_kopi(amount):
    return f"{amount / 100_000_000:.8f}"


def show_status(runtime):
    tips = []

    for name, node, server, path in runtime:
        tip = node.chain.tip().hash_hex()
        tips.append(tip)
        print(
            f"{name}: height={node.chain.height()} "
            f"tip={tip[:16]}..."
        )

    if tips and len(set(tips)) == 1:
        print("[STATUS] Semua node memiliki tip yang sama.")
    else:
        print("[STATUS] Tip node belum sama.")


def wait_for_all_nodes(runtime, expected_hash, timeout=20):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if all(
            node.chain.tip().hash_hex() == expected_hash
            for name, node, server, path in runtime
        ):
            return True

        time.sleep(0.1)

    return False


def main():
    config = make_config()
    config.validate()

    if not GENESIS_FILE.exists() or not CONFIG_FILE.exists():
        raise RuntimeError(
            "Genesis belum tersedia. Jalankan "
            "python run_testnet_genesis_v2.py terlebih dahulu."
        )

    # Strict JSON: tolak duplicate keys dan konstanta nonstandar.
    stored_config = strict_json_loads(
        CONFIG_FILE.read_text(encoding="utf-8")
    )

    if stored_config != config.to_dict():
        raise RuntimeError("Genesis config tidak cocok!")

    genesis_chain = load_chain(GENESIS_FILE)

    if not genesis_chain.blocks:
        raise RuntimeError("File genesis kosong!")

    genesis_hash = genesis_chain.tip().hash_hex()

    if genesis_chain.height() != 0:
        raise RuntimeError("File genesis bukan chain height 0!")

    print("=" * 55)
    print("             KOPI CHAIN TESTNET V2")
    print("=" * 55)
    print("Network ID :", config.network_id)
    print("Genesis    :", genesis_hash)
    print()

    runtime = []
    stop_event = threading.Event()
    saver = None

    try:
        # Membuat tiga node dengan state independen.
        for name, port in NODES:
            node, server, chain_file = create_node(
                name,
                port,
                config,
                genesis_hash,
            )

            runtime.append(
                (name, node, server, chain_file)
            )

            print(f"[READY] {name} | {HOST}:{port}")

        # Menyalakan ketiga P2P server.
        for name, node, server, path in runtime:
            server.start()
            print(f"[ONLINE] {name}")
            time.sleep(0.5)

        # Memastikan semua node mempunyai chain yang sama.
        for name, node, server, path in runtime:
            if name != "node-a":
                accepted = sync_from_peer(
                    node,
                    HOST,
                    runtime[0][2].port,
                    peer_id=name,
                    max_timestamp=min(
                        int(time.time()),
                        0xFFFFFFFF,
                    ),
                    timeout=10,
                    genesis_outputs=config.to_genesis_outputs(),
                    genesis_config=config,
                    persist_path=path,
                )

                print(
                    f"[SYNC] {name}: {accepted} block(s)"
                )

        # Membentuk jaringan ring A -> B -> C -> A.
        for index in range(3):
            name, node, server, path = runtime[index]

            next_name, next_node, next_server, next_path = (
                runtime[(index + 1) % 3]
            )

            remote_id = connect_with_retry(
                server,
                HOST,
                next_server.port,
                next_name,
            )

            print(
                f"[PEER] {name} connected to {remote_id}"
            )

        # Verifikasi tip dan UTXO seluruh node.
        expected = runtime[0][1].chain.tip().hash_hex()

        for name, node, server, path in runtime:
            if node.chain.tip().hash_hex() != expected:
                raise RuntimeError(
                    f"{name}: Tip hash berbeda!"
                )

            if (
                node.utxo_set._entries
                != runtime[0][1].utxo_set._entries
            ):
                raise RuntimeError(
                    f"{name}: UTXO berbeda!"
                )

        print()
        print("=" * 55)
        print("THREE NODE TESTNET: ONLINE")
        print("=" * 55)

        for name, node, server, path in runtime:
            print(
                f"{name}: height={node.chain.height()} "
                f"tip={node.chain.tip().hash_hex()[:16]}..."
            )

        print()
        print("Tekan CTRL+C untuk menghentikan testnet.")

        saver = threading.Thread(
            target=persistence_loop,
            args=(
                [
                    (name, node, path)
                    for name, node, server, path in runtime
                ],
                stop_event,
            ),
            name="kopi-persistence",
            daemon=True,
        )

        saver.start()

        wallet = load_miner_wallet()
        miner = CPUMinerV2(
            runtime[0][1],
            wallet.address,
            server=runtime[0][2],
        )

        print("MINER ADDRESS:", wallet.address)
        print("Perintah: mine | status | help | quit")

        while True:
            try:
                command = input("KOPI> ").strip().lower()
            except EOFError:
                break

            if command in ("quit", "exit"):
                break

            elif command == "help":
                print("mine   : tambang satu blok")
                print("status : status ketiga node")
                print("help   : bantuan")
                print("quit   : hentikan testnet")

            elif command == "status":
                show_status(runtime)

            elif command == "mine":
                try:
                    block = miner.mine_once()
                    block_hash = block.hash_hex()

                    print("[MINED] height:", block.height)
                    print("[MINED] hash  :", block_hash)
                    print(
                        "[REWARD] ",
                        format_kopi(block.transactions[0].payout),
                        "KOPI",
                    )

                    synced = wait_for_all_nodes(
                        runtime,
                        block_hash,
                        timeout=20,
                    )

                    if synced:
                        for name, node, server, path in runtime:
                            persist_node(node, path)
                        print("[SYNC] Ketiga node menerima blok yang sama.")
                    else:
                        print("[WARNING] Sinkronisasi belum selesai.")
                        show_status(runtime)

                except Exception as exc:
                    print("[MINING ERROR]", type(exc).__name__, str(exc))

            elif command:
                print("Perintah tidak dikenal. Ketik help.")


    except KeyboardInterrupt:
        print(
            "\n[STOP] Menghentikan Kopi Chain Testnet..."
        )

    finally:
        # 1. Minta persistence loop berhenti.
        stop_event.set()

        # 2. Tutup semua server dan sesi peer.
        for name, node, server, path in reversed(runtime):
            try:
                server.close()
            except Exception as exc:
                print(f"[CLOSE ERROR] {name}: {exc}")

        # 3. Tunggu persistence loop selesai.
        if saver is not None and saver.is_alive():
            saver.join()

        # 4. Simpan chain terakhir setelah aktivitas berhenti.
        for name, node, server, path in runtime:
            try:
                persist_node(node, path)
                print(f"[SAVED] {name}")
            except Exception as exc:
                print(f"[SAVE ERROR] {name}: {exc}")

        print("[STOPPED] Testnet dihentikan.")


if __name__ == "__main__":
    main()
