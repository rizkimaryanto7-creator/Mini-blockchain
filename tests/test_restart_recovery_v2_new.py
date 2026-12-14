import tempfile
from pathlib import Path

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.state_replay_v2_new import rebuild_utxo
from src.storage_v2 import load_chain, save_chain
from src.transaction_v2 import OutPoint


NETWORK_ID = "kopi-mainnet-1"


def test_restart_restores_chain_and_genesis_utxo():
    original_chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
    genesis_outpoint = OutPoint("ab" * 32, 0)
    genesis_outputs = [(genesis_outpoint, 500, "alice")]

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "chain.json"

        save_chain(original_chain, path)
        restored_chain = load_chain(path)

        restored_utxo = rebuild_utxo(
            restored_chain,
            genesis_outputs,
            network_id=NETWORK_ID,
        )

    assert restored_chain.blocks == []
    assert len(restored_utxo) == 1

    entry = restored_utxo.get(genesis_outpoint)
    assert entry is not None
    assert entry.amount == 500
    assert entry.recipient_address == "alice"


def test_restart_fails_closed_if_chain_file_is_missing():
    with tempfile.TemporaryDirectory() as directory:
        missing_path = Path(directory) / "missing-chain.json"

        try:
            load_chain(missing_path)
        except ValueError:
            pass
        else:
            raise AssertionError("File chain yang hilang harus ditolak")
