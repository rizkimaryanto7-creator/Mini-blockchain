import tempfile
from pathlib import Path

from src.block_v2 import BlockV2
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy
from src.chain_v2 import ChainV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.crypto_v2 import (
    address_from_public_key,
    public_key_from_private_key,
    sign_transaction_v2,
)
from src.state_replay_v2_new import rebuild_utxo
from src.storage_v2 import load_chain, save_chain
from src.transaction_v2 import (
    OutPoint,
    TransactionV2,
    TxInput,
    TxOutput,
)

NETWORK_ID = "kopi-mainnet-1"
KEY_A = "01".zfill(64)
KEY_B = "02".zfill(64)
KEY_C = "03".zfill(64)

ADDRESS_A = address_from_public_key(public_key_from_private_key(KEY_A))
ADDRESS_B = address_from_public_key(public_key_from_private_key(KEY_B))
ADDRESS_C = address_from_public_key(public_key_from_private_key(KEY_C))

GENESIS_OUTPOINT = OutPoint("a" * 64, 0)



def make_block(height, previous_hash, timestamp, transaction, fees=0):
    transactions = []
    if height > 0:
        transactions.append(CoinbaseV2(
            network_id=NETWORK_ID,
            height=height,
            miner_address=ADDRESS_A,
            subsidy=block_subsidy(height),
            fees=fees,
        ))
    transactions.append(transaction)
    txids = [tx.txid() for tx in transactions]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise RuntimeError("Gagal menambang blok tes")
    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=tuple(transactions),
    )

def test_restart_restores_signed_multiblock_utxo_state():
    # Transaksi pertama: Alice mengirim 100 menjadi 90 kepada Bob.
    tx1 = TransactionV2(
        inputs=[TxInput(outpoint=GENESIS_OUTPOINT)],
        outputs=[TxOutput(90, ADDRESS_B)],
    )
    signed1 = sign_transaction_v2(
        tx1,
        NETWORK_ID,
        [(100, ADDRESS_A)],
        [KEY_A],
    )

    block1 = make_block(0, "00" * 32, 100, signed1)

    # Transaksi kedua: Bob mengirim 90 menjadi 70 kepada Carol.
    first_output = OutPoint(signed1.txid(), 0)
    tx2 = TransactionV2(
        inputs=[TxInput(outpoint=first_output)],
        outputs=[TxOutput(70, ADDRESS_C)],
    )
    signed2 = sign_transaction_v2(
        tx2,
        NETWORK_ID,
        [(90, ADDRESS_B)],
        [KEY_B],
    )

    block2 = make_block(1, block1.header.hash_hex(), 101, signed2, fees=20)

    original_chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
    original_chain.add_block(block1, max_timestamp=200)
    original_chain.add_block(block2, max_timestamp=200)

    genesis_outputs = [(GENESIS_OUTPOINT, 100, ADDRESS_A)]

    before_restart = rebuild_utxo(
        original_chain,
        genesis_outputs,
        network_id=NETWORK_ID,
    )

    final_outpoint = OutPoint(signed2.txid(), 0)
    before_entry = before_restart.get(final_outpoint)

    assert before_entry is not None
    assert before_entry.amount == 70
    assert before_entry.recipient_address == ADDRESS_C

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "signed-chain.json"
        save_chain(original_chain, path)
        restored_chain = load_chain(path)

    # Pastikan tanda tangan dan transaksi tetap tersimpan.
    assert len(restored_chain.blocks) == 2
    restored_tx1 = restored_chain.blocks[0].transactions[0]
    restored_tx2 = restored_chain.blocks[1].transactions[1]

    assert restored_tx1.txid() == signed1.txid()
    assert restored_tx2.txid() == signed2.txid()
    assert restored_tx1.inputs[0].signature_hex
    assert restored_tx2.inputs[0].signature_hex

    after_restart = rebuild_utxo(
        restored_chain,
        genesis_outputs,
        network_id=NETWORK_ID,
    )

    assert after_restart.get(GENESIS_OUTPOINT) is None
    assert after_restart.get(first_output) is None

    after_entry = after_restart.get(final_outpoint)
    assert after_entry is not None
    assert after_entry.amount == before_entry.amount
    assert after_entry.recipient_address == before_entry.recipient_address
    assert len(after_restart) == len(before_restart) == 2
