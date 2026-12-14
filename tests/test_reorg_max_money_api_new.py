import inspect

from src.state_replay_v2 import rebuild_utxo


def test_rebuild_utxo_exposes_max_money_configuration():
    parameters = inspect.signature(rebuild_utxo).parameters

    assert "max_money" in parameters, (
        "rebuild_utxo belum menyediakan parameter max_money; "
        "reorg belum bisa meneruskan batas uang khusus node."
    )
