"""Kopi Chain V2: runner genesis testnet lokal."""
import json
import time
from pathlib import Path

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain, save_chain


NETWORK_ID = "kopi-testnet-1"
MAX_MONEY = 21_000_000 * 100_000_000
INITIAL_ALLOCATION = 1_000_000 * 100_000_000


def make_config():
    return GenesisConfig(
        network_id=NETWORK_ID,
        timestamp=1_760_000_000,
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
        max_money=MAX_MONEY,
        allocations=(
            GenesisAllocation("kopi-testnet-faucet", INITIAL_ALLOCATION),
        ),
    )


def write_config_safely(path: Path, config: GenesisConfig):
    expected = json.dumps(
        config.to_dict(), sort_keys=True, indent=2
    ) + "\n"

    if path.exists():
        if path.read_text() != expected:
            raise RuntimeError(
                f"Konfigurasi berbeda dari konfigurasi runner: {path}. "
                "File tidak diubah."
            )
        print("Genesis config dimuat:", path)
        return

    with path.open("x", encoding="utf-8") as f:
        f.write(expected)
    print("Genesis config dibuat:", path)


def create_genesis(config: GenesisConfig) -> ChainV2:
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )

    txids = [config.genesis_txid()]
    header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(txids),
        timestamp=config.timestamp,
        bits=config.initial_bits,
        nonce=0,
    )

    if not header.mine(config.pow_limit_bits):
        raise RuntimeError("Mining genesis gagal")

    block = BlockV2(
        height=0,
        header=header,
        txids=txids,
        transactions=None,
    )
    chain.add_block(block, max_timestamp=config.timestamp)
    return chain


def main():
    data_dir = Path("data/kopi-testnet-genesis-v2")
    data_dir.mkdir(parents=True, exist_ok=True)

    config = make_config()
    config.validate()

    config_path = data_dir / "genesis-config.json"
    chain_path = data_dir / "chain-genesis-v2.json"

    write_config_safely(config_path, config)

    if chain_path.exists():
        chain = load_chain(chain_path)
        print("Chain dimuat:", chain_path)
    else:
        chain = create_genesis(config)

        # Validasi genesis dan UTXO sebelum menyimpan chain baru.
        utxos = rebuild_utxo(
            chain,
            config.to_genesis_outputs(),
            network_id=config.network_id,
            max_money=config.max_money,
            genesis_config=config,
        )

        save_chain(chain, chain_path)
        print("Genesis chain dibuat:", chain_path)
        print("UTXO awal:", len(utxos))

    # Selalu validasi chain yang dimuat, bukan hanya chain baru.
    utxos = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=config.network_id,
        max_money=config.max_money,
        genesis_config=config,
    )

    reloaded = load_chain(chain_path)
    rebuilt_again = rebuild_utxo(
        reloaded,
        config.to_genesis_outputs(),
        network_id=config.network_id,
        max_money=config.max_money,
        genesis_config=config,
    )

    if reloaded.tip().hash_hex() != chain.tip().hash_hex():
        raise RuntimeError("Tip hash berubah setelah restart")

    if len(utxos) != len(rebuilt_again):
        raise RuntimeError("Jumlah UTXO berubah setelah restart")

    print()
    print("Network:", config.network_id)
    print("Genesis config hash:", config.config_hash())
    print("Genesis TXID:", config.genesis_txid())
    print("Height:", reloaded.height())
    print("Tip hash:", reloaded.tip().hash_hex())
    print("Chainwork:", reloaded.chainwork())
    print("UTXO count:", len(rebuilt_again))
    print("Initial allocated units:", INITIAL_ALLOCATION)
    print("Genesis replay: PASS")
    print("Restart check: PASS")
    print("Status: single-node testnet bootstrap; P2P belum aktif.")


if __name__ == "__main__":
    main()
