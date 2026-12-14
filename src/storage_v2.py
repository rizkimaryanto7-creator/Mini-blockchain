"""Penyimpanan JSON untuk blockchain V2 eksperimental."""

import json
import os
import tempfile
from pathlib import Path

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.consensus_v2 import BlockHeader
from src.strict_json_v2 import strict_json_loads
from src.transaction_v2 import (
    OutPoint,
    TransactionV2,
    TxInput,
    TxOutput,
)
from src.coinbase_v2 import CoinbaseV2

FORMAT_VERSION = 3
PREVIOUS_FORMAT_VERSION = 2
LEGACY_FORMAT_VERSION = 1
def _transaction_from_dict(data):
    """Bangun transaksi dari JSON dengan pemeriksaan struktur ketat."""
    if not isinstance(data, dict):
        raise ValueError("Struktur transaksi tersimpan tidak valid")

    if data.get("type") == "coinbase":
        legacy_keys = {
            "type", "network_id", "height", "miner_address", "subsidy", "fees"
        }
        founder_keys = legacy_keys | {"founder_address"}

        if set(data) == legacy_keys:
            founder_address = None
        elif set(data) == founder_keys:
            founder_address = data["founder_address"]
        else:
            raise ValueError("Struktur coinbase tersimpan tidak valid")

        tx = CoinbaseV2(
            network_id=data["network_id"],
            height=data["height"],
            miner_address=data["miner_address"],
            subsidy=data["subsidy"],
            fees=data["fees"],
            founder_address=founder_address,
        )
        tx.validate()
        return tx

    if set(data) != {"version", "inputs", "outputs"}:
        raise ValueError("Struktur transaksi tersimpan tidak valid")

    if not isinstance(data["inputs"], list):
        raise ValueError("Daftar input transaksi tidak valid")
    if not isinstance(data["outputs"], list):
        raise ValueError("Daftar output transaksi tidak valid")

    inputs = []
    for item in data["inputs"]:
        if not isinstance(item, dict) or set(item) != {
            "outpoint", "public_key_hex", "signature_hex"
        }:
            raise ValueError("Struktur input tersimpan tidak valid")

        point = item["outpoint"]
        if not isinstance(point, dict) or set(point) != {
            "txid", "output_index"
        }:
            raise ValueError("Outpoint tersimpan tidak valid")

        inputs.append(
            TxInput(
                outpoint=OutPoint(
                    txid=point["txid"],
                    output_index=point["output_index"],
                ),
                public_key_hex=item["public_key_hex"],
                signature_hex=item["signature_hex"],
            )
        )

    outputs = []
    for item in data["outputs"]:
        if not isinstance(item, dict) or set(item) != {
            "amount", "recipient_address"
        }:
            raise ValueError("Struktur output tersimpan tidak valid")

        outputs.append(
            TxOutput(
                amount=item["amount"],
                recipient_address=item["recipient_address"],
            )
        )

    tx = TransactionV2(
        inputs=inputs,
        outputs=outputs,
        version=data["version"],
    )
    tx.validate_structure()
    return tx


def save_chain(chain: ChainV2, path: str | Path) -> None:
    """Simpan chain tervalidasi dengan penggantian file secara atomik."""
    if not isinstance(chain, ChainV2):
        raise ValueError("Objek harus berupa ChainV2")

    if chain.blocks:
        from src.fork_choice_v2 import validate_candidate
        chain = validate_candidate(chain)

    records = []
    for block in chain.blocks:
        record = {
            "height": block.height,
            "version": block.header.version,
            "previous_hash": block.header.previous_hash,
            "merkle_root_hash": block.header.merkle_root,
            "timestamp": block.header.timestamp,
            "bits": block.header.bits,
            "nonce": block.header.nonce,
            "txids": block.txids,
            "transactions": (
                [
                    (
                        tx.to_dict()
                        if isinstance(tx, CoinbaseV2)
                        else tx.to_dict(include_signatures=True)
                    )
                    for tx in block.transactions
                ]
                if block.transactions is not None
                else None
            ),
        }
        records.append(record)

    payload = {
        "format_version": FORMAT_VERSION,
        "pow_limit_bits": chain.pow_limit_bits,
        "initial_bits": chain.initial_bits,
        "blocks": records,
    }

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            prefix=destination.name + ".",
            suffix=".tmp",
            delete=False,
        ) as file:
            temp_name = file.name
            json.dump(
                payload,
                file,
                separators=(",", ":"),
                sort_keys=True,
            )
            file.flush()
            os.fsync(file.fileno())

        os.replace(temp_name, destination)
        temp_name = None
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def load_chain(path: str | Path) -> ChainV2:
    """Muat dan validasi chain format V1 lama atau format V2 baru."""
    source = Path(path)

    try:
        with source.open("r", encoding="utf-8") as file:
            payload = strict_json_loads(file.read())
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("File blockchain tidak dapat dibaca") from exc

    if not isinstance(payload, dict):
        raise ValueError("Format file blockchain tidak valid")

    format_version = payload.get("format_version")
    if type(format_version) is not int or format_version not in (
        LEGACY_FORMAT_VERSION,
        PREVIOUS_FORMAT_VERSION,
        FORMAT_VERSION,
    ):
        raise ValueError("Versi format blockchain tidak didukung")

    expected_payload_keys = {
        "format_version", "pow_limit_bits", "blocks"
    }
    if format_version == FORMAT_VERSION:
        expected_payload_keys.add("initial_bits")

    if set(payload) != expected_payload_keys:
        raise ValueError("Struktur file blockchain tidak valid")

    pow_limit_bits = payload["pow_limit_bits"]
    if type(pow_limit_bits) is not int:
        raise ValueError("pow_limit_bits tidak valid")

    initial_bits = payload.get("initial_bits", pow_limit_bits)
    if type(initial_bits) is not int:
        raise ValueError("initial_bits tidak valid")

    records = payload["blocks"]
    if not isinstance(records, list):
        raise ValueError("Daftar blok tidak valid")

    chain = ChainV2(
        pow_limit_bits=pow_limit_bits,
        initial_bits=initial_bits,
    )

    base_keys = {
        "height",
        "version",
        "previous_hash",
        "merkle_root_hash",
        "timestamp",
        "bits",
        "nonce",
        "txids",
    }
    required_keys = (
        base_keys
        if format_version == LEGACY_FORMAT_VERSION
        else base_keys | {"transactions"}
    )

    for record in records:
        if (
            not isinstance(record, dict)
            or set(record) != required_keys
        ):
            raise ValueError("Struktur data blok tidak valid")

        try:
            header = BlockHeader(
                version=record["version"],
                previous_hash=record["previous_hash"],
                merkle_root_hash=record["merkle_root_hash"],
                timestamp=record["timestamp"],
                bits=record["bits"],
                nonce=record["nonce"],
            )

            raw_transactions = record.get("transactions")
            transactions = None

            if raw_transactions is not None:
                if not isinstance(raw_transactions, list):
                    raise ValueError("Daftar transaksi tersimpan tidak valid")
                transactions = tuple(
                    _transaction_from_dict(item)
                    for item in raw_transactions
                )

            block = BlockV2(
                height=record["height"],
                header=header,
                txids=record["txids"],
                transactions=transactions,
            )

            # Pemulihan historis tidak memakai jam dinding perangkat.
            # Validasi urutan waktu antarb lok dilakukan oleh ChainV2 (MTP).
            chain.add_block(block, max_timestamp=None)
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError("Ditemukan blok yang tidak valid") from exc

    return chain
