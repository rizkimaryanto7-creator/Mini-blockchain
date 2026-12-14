from pathlib import Path

from run_testnet_genesis_v2 import make_config
from src.storage_v2 import load_chain
from src.state_replay_v2 import rebuild_utxo
from src.transaction_v2 import OutPoint
from src.subsidy_v1 import block_subsidy

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/kopi-testnet-v2"

MINER_ADDRESS = "tkopi1psz9j69kxee6499ksynsqyr5wmyj8ru5ywp955"

COIN = 100_000_000
EXPECTED_HEIGHT = 1
EXPECTED_REWARD = 50 * COIN

def main():
    config = make_config()
    config.validate()

    genesis_path = (
        ROOT / "data/kopi-testnet-genesis-v2"
        / "chain-genesis-v2.json"
    )
    genesis_hash = load_chain(genesis_path).tip().hash_hex()

    results = []

    print("=" * 58)
    print("          KOPI TESTNET V2 - STATE AUDIT")
    print("=" * 58)

    for name in ("node-a", "node-b", "node-c"):
        path = DATA / name / "chain.json"

        if not path.exists():
            raise RuntimeError(f"{name}: file chain tidak ditemukan")

        chain = load_chain(path)

        if not chain.blocks:
            raise RuntimeError(f"{name}: chain kosong")

        if chain.blocks[0].hash_hex() != genesis_hash:
            raise RuntimeError(f"{name}: genesis tidak cocok")

        utxo = rebuild_utxo(
            chain,
            config.to_genesis_outputs(),
            network_id=config.network_id,
            max_money=config.max_money,
            genesis_config=config,
        )

        if chain.height() < EXPECTED_HEIGHT:
            raise RuntimeError(f"{name}: blok pertama belum tersedia")

        block = chain.blocks[EXPECTED_HEIGHT]

        if block.height != EXPECTED_HEIGHT:
            raise RuntimeError(f"{name}: tinggi blok tidak cocok")

        if not block.transactions:
            raise RuntimeError(f"{name}: transaksi Coinbase tidak tersedia")

        coinbase = block.transactions[0]

        if coinbase.miner_address != MINER_ADDRESS:
            raise RuntimeError(f"{name}: alamat miner tidak cocok")

        if coinbase.subsidy != block_subsidy(EXPECTED_HEIGHT):
            raise RuntimeError(f"{name}: subsidi Coinbase tidak cocok")

        outpoint = OutPoint(coinbase.txid(), 0)
        entry = utxo.get(outpoint)

        if entry is None:
            raise RuntimeError(f"{name}: UTXO reward miner tidak ditemukan")

        if entry.recipient_address != MINER_ADDRESS:
            raise RuntimeError(f"{name}: penerima UTXO tidak cocok")

        if not entry.is_coinbase or entry.created_height != EXPECTED_HEIGHT:
            raise RuntimeError(f"{name}: metadata Coinbase tidak cocok")

        if entry.amount != EXPECTED_REWARD:
            raise RuntimeError(
                f"{name}: reward tidak sesuai: {entry.amount}"
            )

        result = {
            "name": name,
            "height": chain.height(),
            "tip": chain.tip().hash_hex(),
            "entries": dict(utxo._entries),
            "supply": utxo.issued_supply,
            "balance": sum(
                item.amount
                for item in utxo._entries.values()
                if item.recipient_address == MINER_ADDRESS
            ),
            "reward": entry.amount,
            "created_height": entry.created_height,
            "coinbase_txid": coinbase.txid(),
        }

        results.append(result)

        print()
        print(name.upper())
        print("Height        :", result["height"])
        print("Tip           :", result["tip"])
        print("Coinbase TXID :", result["coinbase_txid"])
        print("Miner reward  :", f"{result['reward'] / COIN:.8f} KOPI")
        print("Miner balance :", f"{result['balance'] / COIN:.8f} KOPI")
        print("Created height:", result["created_height"])
        print("Issued supply :", result["supply"])

    first = results[0]

    assert all(r["tip"] == first["tip"] for r in results)
    assert all(r["height"] == first["height"] for r in results)
    assert all(r["entries"] == first["entries"] for r in results)
    assert all(r["supply"] == first["supply"] for r in results)
    assert all(r["coinbase_txid"] == first["coinbase_txid"] for r in results)
    assert all(r["balance"] == first["balance"] for r in results)

    print()
    print("=" * 58)
    print("CHAIN HASH MATCH : PASS")
    print("UTXO REPLAY      : PASS")
    print("COINBASE METADATA: PASS")
    print("REWARD CHECK     : PASS")
    print("SUPPLY MATCH     : PASS")
    print("THREE NODE STATE : PASS")
    print("=" * 58)


if __name__ == "__main__":
    main()
