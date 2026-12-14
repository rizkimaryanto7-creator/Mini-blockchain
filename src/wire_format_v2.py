"""Wire format V2 untuk serialisasi dan deserialisasi blok jaringan."""

import json

from src.strict_json_v2 import strict_json_loads

from src.block_v2 import BlockV2, MAX_BLOCK_TRANSACTIONS
from src.consensus_v2 import BlockHeader, merkle_root
from src.transaction_v2 import (
    OutPoint,
    TxInput,
    TxOutput,
    TransactionV2,
)

from src.coinbase_v2 import CoinbaseV2

MAX_WIRE_BLOCK_BYTES = 1_000_000
MAX_WIRE_TRANSACTIONS = MAX_BLOCK_TRANSACTIONS


def _require_dict(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} harus berupa object")
    return value


def _require_keys(value, required, name):
    if set(value) != set(required):
        raise ValueError(f"Field {name} tidak sesuai skema")


def _require_uint(value, name, maximum=0xFFFFFFFF):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"{name} harus integer dalam rentang yang valid")
    return value


def _canonical_json(value):
    try:
        raw = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("ascii")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ValueError("Data tidak dapat diserialisasi") from exc

    if len(raw) > MAX_WIRE_BLOCK_BYTES:
        raise ValueError("Payload melewati batas ukuran")
    return raw


def transaction_to_wire(tx):
    if isinstance(tx, CoinbaseV2):
        tx.validate()
        return tx.to_dict()

    if not isinstance(tx, TransactionV2):
        raise ValueError("Objek transaksi tidak valid")
    tx.validate_structure()
    return tx.to_dict(include_signatures=True)


def transaction_from_wire(value):
    value = _require_dict(value, "transaksi")
    if value.get("type") == "coinbase":
        legacy_keys = {
            "type", "network_id", "height", "miner_address",
            "subsidy", "fees",
        }
        founder_keys = legacy_keys | {"founder_address"}
        if set(value) == legacy_keys:
            founder_address = None
        elif set(value) == founder_keys:
            founder_address = value["founder_address"]
        else:
            raise ValueError("Field coinbase tidak sesuai skema")

        tx = CoinbaseV2(
            network_id=value["network_id"],
            height=value["height"],
            miner_address=value["miner_address"],
            subsidy=value["subsidy"],
            fees=value["fees"],
            founder_address=founder_address,
        )
        tx.validate()
        return tx

    _require_keys(value, {"version", "inputs", "outputs"}, "transaksi")

    version = _require_uint(value["version"], "version")
    if version != 1:
        raise ValueError("Versi transaksi tidak didukung")

    inputs_data = value["inputs"]
    outputs_data = value["outputs"]

    if not isinstance(inputs_data, list) or not inputs_data:
        raise ValueError("Daftar input transaksi tidak valid")
    if not isinstance(outputs_data, list) or not outputs_data:
        raise ValueError("Daftar output transaksi tidak valid")

    if len(inputs_data) > 100_000 or len(outputs_data) > 100_000:
        raise ValueError("Jumlah input atau output terlalu besar")

    inputs = []
    for item in inputs_data:
        item = _require_dict(item, "input")
        _require_keys(
            item,
            {"outpoint", "public_key_hex", "signature_hex"},
            "input",
        )

        outpoint_data = _require_dict(item["outpoint"], "outpoint")
        _require_keys(
            outpoint_data,
            {"txid", "output_index"},
            "outpoint",
        )

        outpoint = OutPoint(
            txid=outpoint_data["txid"],
            output_index=outpoint_data["output_index"],
        )
        outpoint.validate()

        public_key = item["public_key_hex"]
        signature = item["signature_hex"]

        if public_key is not None and not isinstance(public_key, str):
            raise ValueError("Public key harus string atau null")
        if signature is not None and not isinstance(signature, str):
            raise ValueError("Signature harus string atau null")

        tx_input = TxInput(
            outpoint=outpoint,
            public_key_hex=public_key,
            signature_hex=signature,
        )
        tx_input.validate()
        inputs.append(tx_input)

    outputs = []
    for item in outputs_data:
        item = _require_dict(item, "output")
        _require_keys(
            item,
            {"amount", "recipient_address"},
            "output",
        )

        output = TxOutput(
            amount=item["amount"],
            recipient_address=item["recipient_address"],
        )
        output.validate()
        outputs.append(output)

    tx = TransactionV2(
        inputs=inputs,
        outputs=outputs,
        version=version,
    )
    tx.validate_structure()
    return tx


def block_to_wire(block):
    if not isinstance(block, BlockV2):
        raise ValueError("Objek blok tidak valid")
    if block.transactions is None:
        raise ValueError("Blok harus membawa transaksi lengkap")

    if type(block.height) is not int or block.height < 0:
        raise ValueError("Height blok tidak valid")
    if not isinstance(block.header, BlockHeader):
        raise ValueError("Header blok tidak valid")
    if not isinstance(block.txids, list):
        raise ValueError("Daftar txids tidak valid")
    if not 1 <= len(block.txids) <= MAX_WIRE_TRANSACTIONS:
        raise ValueError("Jumlah transaksi blok tidak valid")
    if len(block.transactions) != len(block.txids):
        raise ValueError("Jumlah transaksi dan txids berbeda")

    transactions = []
    calculated_txids = []

    for tx in block.transactions:
        transactions.append(transaction_to_wire(tx))
        calculated_txids.append(tx.txid())

    if calculated_txids != block.txids:
        raise ValueError("Txid tidak cocok dengan transaksi")

    if len(set(block.txids)) != len(block.txids):
        raise ValueError("Blok mengandung txid duplikat")

    if block.header.merkle_root != merkle_root(block.txids):
        raise ValueError("Merkle root tidak cocok")

    return {
        "height": block.height,
        "header": {
            "version": block.header.version,
            "previous_hash": block.header.previous_hash,
            "merkle_root": block.header.merkle_root,
            "timestamp": block.header.timestamp,
            "bits": block.header.bits,
            "nonce": block.header.nonce,
        },
        "txids": list(block.txids),
        "transactions": transactions,
    }


def block_from_wire(value):
    value = _require_dict(value, "blok")
    _require_keys(
        value,
        {"height", "header", "txids", "transactions"},
        "blok",
    )

    height = _require_uint(value["height"], "height", (1 << 63) - 1)

    header_data = _require_dict(value["header"], "header")
    _require_keys(
        header_data,
        {
            "version",
            "previous_hash",
            "merkle_root",
            "timestamp",
            "bits",
            "nonce",
        },
        "header",
    )

    header = BlockHeader(
        version=_require_uint(header_data["version"], "version"),
        previous_hash=header_data["previous_hash"],
        merkle_root_hash=header_data["merkle_root"],
        timestamp=_require_uint(header_data["timestamp"], "timestamp"),
        bits=_require_uint(header_data["bits"], "bits"),
        nonce=_require_uint(header_data["nonce"], "nonce"),
    )

    txids = value["txids"]
    transactions_data = value["transactions"]

    if not isinstance(txids, list) or not isinstance(transactions_data, list):
        raise ValueError("txids dan transactions harus berupa list")
    if not 1 <= len(txids) <= MAX_WIRE_TRANSACTIONS:
        raise ValueError("Jumlah transaksi blok tidak valid")
    if len(txids) != len(transactions_data):
        raise ValueError("Jumlah txids dan transaksi berbeda")

    for txid in txids:
        if (
            not isinstance(txid, str)
            or len(txid) != 64
            or any(char not in "0123456789abcdef" for char in txid)
        ):
            raise ValueError("Format txid tidak valid")

    if len(set(txids)) != len(txids):
        raise ValueError("Txid duplikat")

    transactions = [
        transaction_from_wire(item)
        for item in transactions_data
    ]

    calculated_txids = [tx.txid() for tx in transactions]
    if calculated_txids != txids:
        raise ValueError("Txid tidak cocok dengan transaksi")

    if header.merkle_root != merkle_root(txids):
        raise ValueError("Merkle root tidak cocok")

    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=transactions,
    )


def encode_block(block):
    return _canonical_json(block_to_wire(block))


def decode_block(raw):
    if not isinstance(raw, bytes):
        raise ValueError("Payload blok harus berupa bytes")
    if not raw or len(raw) > MAX_WIRE_BLOCK_BYTES:
        raise ValueError("Ukuran payload blok tidak valid")

    try:
        value = strict_json_loads(raw.decode("ascii"))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("JSON blok tidak valid") from exc

    return block_from_wire(value)
