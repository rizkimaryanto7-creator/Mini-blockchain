"""Server TCP P2P V2 untuk handshake dan pertukaran tip testnet."""

import socket
import threading
import time

from src.peer_transport_v2 import PeerTransport
from src.peer_manager_v2 import PeerManagerV2
from src.wire_format_v2 import transaction_to_wire, transaction_from_wire

PROTOCOL_VERSION = 1


class P2PServerV2:
    """Melayani handshake, ping, dan permintaan tip untuk satu jaringan."""

    def __init__(
        self,
        node,
        *,
        peer_id: str,
        host: str = "0.0.0.0",
        port: int = 18444,
        timeout: float = 10.0,
    ):
        if not isinstance(peer_id, str) or not peer_id or len(peer_id) > 128:
            raise ValueError("peer_id tidak valid")
        if not isinstance(host, str) or not host:
            raise ValueError("host tidak valid")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("port tidak valid")

        self.node = node
        self.peer_id = peer_id
        self.host = host
        self.port = port
        self.timeout = timeout
        self._server = None
        self._thread = None
        self._stopping = threading.Event()
        self.peer_manager = PeerManagerV2(local_peer_id=peer_id)
        self._outbound_sessions = {}
        self._outbound_sessions_lock = threading.RLock()

        # Batasi jumlah koneksi masuk yang sedang ditangani.
        self._inbound_slots = threading.BoundedSemaphore(32)

    def _message(self, message_type, **fields):
        return {
            "version": PROTOCOL_VERSION,
            "type": message_type,
            **fields,
        }

    def _tip_fields(self):
        chain = self.node.chain
        tip = chain.tip()

        if tip is None:
            return {
                "height": 0,
                "block_hash": "0" * 64,
                "chainwork": "0",
            }

        return {
            "height": chain.height(),
            "block_hash": tip.hash_hex(),
            "chainwork": str(chain.chainwork()),
        }

    def _block_payload(self, block):
        """Gunakan wire format resmi untuk blok normal; genesis punya format khusus."""
        if block.transactions is not None:
            from .wire_format_v2 import block_to_wire
            return block_to_wire(block)

        # Genesis dibuat dari GenesisConfig, bukan transaksi normal.
        return {
            "height": block.height,
            "version": block.header.version,
            "previous_hash": block.header.previous_hash,
            "merkle_root_hash": block.header.merkle_root,
            "timestamp": block.header.timestamp,
            "bits": block.header.bits,
            "nonce": block.header.nonce,
            "txids": block.txids,
            "transactions": None,
        }


    def _has_inventory_item(self, kind, item_hash):
        if kind == "block":
            return any(
                block.hash_hex() == item_hash
                for block in self.node.chain.blocks
            )
        if kind == "transaction":
            return self.node.mempool.get(item_hash) is not None
        return False

    def _send_mempool_inventory(self, transport):
        txids = self.node.mempool.txids()
        for offset in range(0, len(txids), 500):
            items = [
                {"kind": "transaction", "hash": txid}
                for txid in txids[offset:offset + 500]
            ]
            transport.send(self._message("inventory", items=items))

    def _request_inventory_items(
        self, transport, items, pending_block_hashes,
        pending_transaction_hashes,
    ):
        for item in items:
            kind = item["kind"]
            item_hash = item["hash"]
            pending = (
                pending_block_hashes if kind == "block"
                else pending_transaction_hashes
            )
            pending.add(item_hash)
            try:
                transport.send(self._message(
                    "get_data", kind=kind, item_hash=item_hash,
                ))
            except (OSError, ConnectionError, ValueError):
                pending.discard(item_hash)
                self.peer_manager.forget_seen(kind, item_hash)
                raise

    def _serve_connection_limited(self, sock, address):
        """Jamin slot koneksi masuk dilepas setelah handler selesai."""
        try:
            self._serve_connection(sock, address)
        finally:
            self._inbound_slots.release()

    def _serve_connection(self, sock, address):
        transport = PeerTransport(sock, timeout=self.timeout)

        try:
            # Pesan pertama wajib hello.
            hello = transport.receive()
            if hello["type"] != "hello":
                transport.send(self._message(
                    "reject",
                    code="HELLO_REQUIRED",
                    reason="Pesan pertama wajib hello",
                ))
                return

            if hello["network_id"] != self.node.network_id:
                transport.send(self._message(
                    "reject",
                    code="WRONG_NETWORK",
                    reason="Network ID peer berbeda",
                ))
                return

            transport.send(self._message(
                "hello",
                peer_id=self.peer_id,
                network_id=self.node.network_id,
                height=max(0, self.node.chain.height()),
            ))

            remote_peer_id = hello["peer_id"]
            self.peer_manager.register(remote_peer_id, transport)
            pending_block_hashes = set()
            pending_transaction_hashes = set()

            while not self._stopping.is_set():
                message = transport.receive()
                kind = message["type"]

                if kind == "ping":
                    transport.send(self._message(
                        "pong",
                        nonce=message["nonce"],
                    ))

                elif kind == "get_tip":
                    transport.send(self._message(
                        "tip",
                        **self._tip_fields(),
                    ))

                elif kind == "get_headers":
                    start_height = message["start_height"]
                    count = message["count"]

                    # Batasi respons sesuai batas protokol.
                    if (
                        type(start_height) is not int
                        or start_height < 0
                        or type(count) is not int
                        or not 1 <= count <= 200
                    ):
                        transport.send(self._message(
                            "reject",
                            code="INVALID_HEADER_REQUEST",
                            reason="Rentang header tidak valid",
                        ))
                        continue

                    blocks = self.node.chain.blocks
                    items = []

                    for height in range(
                        start_height,
                        min(start_height + count, len(blocks)),
                    ):
                        block = blocks[height]
                        items.append({
                            "height": height,
                            "block_hash": block.hash_hex(),
                            "previous_hash": block.header.previous_hash,
                        })

                    transport.send(self._message(
                        "headers",
                        items=items,
                    ))

                elif kind == "get_block":
                    requested_hash = message["block_hash"]

                    if (
                        not isinstance(requested_hash, str)
                        or len(requested_hash) != 64
                        or any(c not in "0123456789abcdef"
                               for c in requested_hash)
                    ):
                        transport.send(self._message(
                            "reject",
                            code="INVALID_BLOCK_HASH",
                            reason="Format hash blok tidak valid",
                        ))
                        continue

                    found = None
                    for candidate in self.node.chain.blocks:
                        if candidate.hash_hex() == requested_hash:
                            found = candidate
                            break

                    if found is None:
                        transport.send(self._message(
                            "reject",
                            code="BLOCK_NOT_FOUND",
                            reason="Blok tidak ditemukan",
                        ))
                        continue

                    # Pastikan hash aktual sesuai dengan permintaan peer.
                    actual_hash = found.hash_hex()
                    if actual_hash != requested_hash:
                        transport.send(self._message(
                            "reject",
                            code="BLOCK_HASH_MISMATCH",
                            reason="Hash blok tidak cocok",
                        ))
                        continue

                    transport.send(self._message(
                        "block",
                        block_hash=actual_hash,
                        payload=self._block_payload(found),
                    ))

                elif kind == "get_mempool":
                    self._send_mempool_inventory(transport)

                elif kind == "inventory":
                    # ACK tetap dikirim sebelum permintaan data.
                    items = self.peer_manager.unknown_items(
                        message["items"], self._has_inventory_item,
                    )

                    transport.send(self._message(
                        "inventory_ack",
                        accepted_count=len(message["items"]),
                    ))

                    self._request_inventory_items(
                        transport, items, pending_block_hashes,
                        pending_transaction_hashes,
                    )

                elif kind == "block":
                    block_hash = message["block_hash"]

                    # Jangan menerima blok yang tidak sedang diminta.
                    if block_hash not in pending_block_hashes:
                        transport.send(self._message(
                            "reject",
                            code="UNSOLICITED_BLOCK",
                            reason="Blok tidak cocok dengan permintaan aktif",
                        ))
                        continue

                    try:
                        receive_and_accept_block(
                            self.node,
                            message["payload"],
                            block_hash,
                            max_timestamp=min(
                                int(time.time()), 0xFFFFFFFF
                            ),
                        )
                    except (ValueError, TypeError, KeyError):
                        pending_block_hashes.discard(block_hash)
                        self.peer_manager.forget_seen(
                            "block", block_hash
                        )
                        transport.send(self._message(
                            "reject",
                            code="INVALID_BLOCK",
                            reason="Blok gagal melewati validasi",
                        ))
                        continue

                    pending_block_hashes.discard(block_hash)
                    self.broadcast_block(
                        block_hash,
                        exclude_peer=remote_peer_id,
                    )

                elif kind == "get_data":
                    data_kind = message["kind"]
                    requested_hash = message["item_hash"]

                    if data_kind == "transaction":
                        tx = self.node.mempool.get(requested_hash)
                        if tx is None:
                            transport.send(self._message(
                                "reject", code="TRANSACTION_NOT_FOUND",
                                reason="Transaksi tidak ditemukan di mempool",
                            ))
                            continue
                        transport.send(self._message(
                            "transaction", txid=requested_hash,
                            payload=transaction_to_wire(tx),
                        ))
                        continue

                    if data_kind != "block":
                        transport.send(self._message(
                            "reject", code="DATA_KIND_UNSUPPORTED",
                            reason="Jenis data tidak didukung",
                        ))
                        continue

                    found = None
                    for candidate in self.node.chain.blocks:
                        if candidate.hash_hex() == requested_hash:
                            found = candidate
                            break

                    if found is None:
                        transport.send(self._message(
                            "reject",
                            code="BLOCK_NOT_FOUND",
                            reason="Blok yang diminta tidak ditemukan",
                        ))
                        continue

                    actual_hash = found.hash_hex()
                    if actual_hash != requested_hash:
                        transport.send(self._message(
                            "reject",
                            code="BLOCK_HASH_MISMATCH",
                            reason="Hash blok tidak cocok",
                        ))
                        continue

                    transport.send(self._message(
                        "block",
                        block_hash=actual_hash,
                        payload=self._block_payload(found),
                    ))

                elif kind == "transaction":
                    txid = message["txid"]
                    if txid not in pending_transaction_hashes:
                        transport.send(self._message(
                            "reject", code="UNSOLICITED_TRANSACTION",
                            reason="Transaksi tidak diminta oleh node",
                        ))
                        continue

                    try:
                        tx = transaction_from_wire(message["payload"])
                        if tx.txid() != txid:
                            raise ValueError("Txid transaksi tidak cocok")
                        accepted = self.node.mempool.add_transaction(tx)
                    except (ValueError, TypeError, KeyError):
                        pending_transaction_hashes.discard(txid)
                        self.peer_manager.forget_seen("transaction", txid)
                        transport.send(self._message(
                            "reject", code="INVALID_TRANSACTION",
                            reason="Transaksi gagal melewati validasi",
                        ))
                        continue

                    pending_transaction_hashes.discard(txid)
                    if accepted:
                        self.broadcast_transaction(
                            txid, exclude_peer=remote_peer_id,
                        )

                else:
                    transport.send(self._message(
                        "reject",
                        code="UNSUPPORTED",
                        reason="Jenis pesan belum didukung server",
                    ))

        except (OSError, ConnectionError, ValueError, KeyError):
            # Peer terputus, timeout, atau mengirim pesan tidak valid.
            pass
        finally:
            if "remote_peer_id" in locals():
                self.peer_manager.unregister(remote_peer_id, transport)
            transport.close()

    def broadcast_block(self, block_hash, *, exclude_peer=None):
        """Siarkan inventory blok yang sudah ada di rantai lokal."""
        if (
            not isinstance(block_hash, str)
            or len(block_hash) != 64
            or any(c not in "0123456789abcdef" for c in block_hash)
        ):
            raise ValueError("Hash blok tidak valid")

        if not any(
            block.hash_hex() == block_hash
            for block in self.node.chain.blocks
        ):
            raise ValueError("Blok belum ada di rantai lokal")

        return self.peer_manager.broadcast_inventory(
            [{"kind": "block", "hash": block_hash}],
            exclude_peer=exclude_peer,
        )


    def broadcast_transaction(self, txid, *, exclude_peer=None):
        """Siarkan inventory transaksi yang tersimpan di mempool."""
        if self.node.mempool.get(txid) is None:
            raise ValueError("Transaksi belum ada di mempool")
        return self.peer_manager.broadcast_inventory(
            [{"kind": "transaction", "hash": txid}],
            exclude_peer=exclude_peer,
        )

    def submit_transaction(self, tx):
        """Validasi transaksi lokal, simpan, lalu siarkan ke peer."""
        accepted = self.node.mempool.add_transaction(tx)
        if accepted:
            self.broadcast_transaction(tx.txid())
        return accepted

    def connect_peer(self, host, port, *, timeout=None):
        """Buat koneksi peer keluar dengan satu thread pembaca pesan."""
        timeout = self.timeout if timeout is None else timeout
        if not isinstance(host, str) or not host:
            raise ValueError("host peer tidak valid")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("port peer tidak valid")
        if self._stopping.is_set():
            raise RuntimeError("Server sedang dihentikan")

        sock = socket.create_connection(
            (host, port),
            timeout=timeout,
        )
        transport = PeerTransport(sock, timeout=timeout)
        remote_peer_id = None

        try:
            transport.send(self._message(
                "hello",
                peer_id=self.peer_id,
                network_id=self.node.network_id,
                height=max(0, self.node.chain.height()),
            ))

            response = transport.receive()
            if response["type"] != "hello":
                raise ConnectionError("Handshake peer gagal")
            if response["network_id"] != self.node.network_id:
                raise ConnectionError("Network ID peer berbeda")

            remote_peer_id = response["peer_id"]
            sock.settimeout(None)

            with self._outbound_sessions_lock:
                if self._stopping.is_set():
                    raise RuntimeError("Server sedang dihentikan")
                self.peer_manager.register(remote_peer_id, transport)
                transport.send(self._message("get_mempool"))

                worker = threading.Thread(
                    target=self._serve_outbound_peer,
                    args=(remote_peer_id, transport),
                    name="kopi-p2p-outbound",
                    daemon=True,
                )
                self._outbound_sessions[remote_peer_id] = (
                    transport, worker
                )
                worker.start()

            return remote_peer_id

        except BaseException:
            if remote_peer_id is not None:
                self.peer_manager.unregister(remote_peer_id, transport)
                with self._outbound_sessions_lock:
                    current = self._outbound_sessions.get(remote_peer_id)
                    if current is not None and current[0] is transport:
                        self._outbound_sessions.pop(remote_peer_id, None)
            transport.close()
            raise

    def _serve_outbound_peer(self, remote_peer_id, transport):
        """Satu-satunya pembaca pesan untuk sesi peer keluar."""
        pending_block_hashes = set()
        pending_transaction_hashes = set()

        try:
            while not self._stopping.is_set():
                message = transport.receive()
                kind = message["type"]

                if kind == "ping":
                    transport.send(self._message(
                        "pong",
                        nonce=message["nonce"],
                    ))

                elif kind == "get_mempool":
                    self._send_mempool_inventory(transport)

                elif kind == "get_data":
                    requested_hash = message["item_hash"]

                    if message["kind"] == "transaction":
                        tx = self.node.mempool.get(requested_hash)
                        if tx is None:
                            transport.send(self._message(
                                "reject",
                                code="TRANSACTION_NOT_FOUND",
                                reason="Transaksi tidak ditemukan",
                            ))
                            continue

                        transport.send(self._message(
                            "transaction",
                            txid=requested_hash,
                            payload=transaction_to_wire(tx),
                        ))
                        continue

                    if message["kind"] != "block":
                        transport.send(self._message(
                            "reject",
                            code="DATA_KIND_UNSUPPORTED",
                            reason="Jenis data tidak didukung",
                        ))
                        continue
                    found = next(
                        (
                            block for block in self.node.chain.blocks
                            if block.hash_hex() == requested_hash
                        ),
                        None,
                    )

                    if found is None:
                        transport.send(self._message(
                            "reject",
                            code="BLOCK_NOT_FOUND",
                            reason="Blok yang diminta tidak ditemukan",
                        ))
                        continue

                    actual_hash = found.hash_hex()
                    if actual_hash != requested_hash:
                        transport.send(self._message(
                            "reject",
                            code="BLOCK_HASH_MISMATCH",
                            reason="Hash blok tidak cocok",
                        ))
                        continue

                    transport.send(self._message(
                        "block",
                        block_hash=actual_hash,
                        payload=self._block_payload(found),
                    ))

                elif kind == "inventory":
                    items = self.peer_manager.unknown_items(
                        message["items"],
                        self._has_inventory_item,
                    )

                    transport.send(self._message(
                        "inventory_ack",
                        accepted_count=len(message["items"]),
                    ))

                    self._request_inventory_items(
                        transport,
                        items,
                        pending_block_hashes,
                        pending_transaction_hashes,
                    )

                elif kind == "block":
                    block_hash = message["block_hash"]
                    if block_hash not in pending_block_hashes:
                        transport.send(self._message(
                            "reject",
                            code="UNSOLICITED_BLOCK",
                            reason="Blok tidak cocok dengan permintaan aktif",
                        ))
                        continue

                    try:
                        receive_and_accept_block(
                            self.node,
                            message["payload"],
                            block_hash,
                            max_timestamp=min(
                                int(time.time()), 0xFFFFFFFF
                            ),
                        )
                    except (ValueError, TypeError, KeyError):
                        pending_block_hashes.discard(block_hash)
                        self.peer_manager.forget_seen("block", block_hash)
                        transport.send(self._message(
                            "reject",
                            code="INVALID_BLOCK",
                            reason="Blok gagal melewati validasi",
                        ))
                        continue

                    pending_block_hashes.discard(block_hash)
                    self.broadcast_block(
                        block_hash,
                        exclude_peer=remote_peer_id,
                    )

                elif kind == "transaction":
                    txid = message["txid"]
                    if txid not in pending_transaction_hashes:
                        transport.send(self._message(
                            "reject",
                            code="UNSOLICITED_TRANSACTION",
                            reason="Transaksi tidak cocok dengan permintaan aktif",
                        ))
                        continue

                    try:
                        tx = transaction_from_wire(message["payload"])
                        if tx.txid() != txid:
                            raise ValueError("TXID tidak cocok")
                        accepted = self.node.mempool.add_transaction(tx)
                    except (ValueError, TypeError, KeyError):
                        pending_transaction_hashes.discard(txid)
                        self.peer_manager.forget_seen("transaction", txid)
                        transport.send(self._message(
                            "reject",
                            code="INVALID_TRANSACTION",
                            reason="Transaksi gagal melewati validasi",
                        ))
                        continue

                    pending_transaction_hashes.discard(txid)
                    if accepted:
                        self.broadcast_transaction(
                            txid,
                            exclude_peer=remote_peer_id,
                        )

                # inventory_ack dan reject adalah respons terhadap
                # pesan yang sudah dikirim; tidak membutuhkan aksi tambahan.

        except (OSError, ConnectionError, ValueError, KeyError):
            pass
        finally:
            self.peer_manager.unregister(remote_peer_id, transport)
            with self._outbound_sessions_lock:
                current = self._outbound_sessions.get(remote_peer_id)
                if current is not None and current[0] is transport:
                    self._outbound_sessions.pop(remote_peer_id, None)
            transport.close()

    def start(self):
        """Mulai menerima koneksi di thread latar belakang."""
        if self._server is not None:
            raise RuntimeError("Server sudah berjalan")

        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((self.host, self.port))
        server.listen(32)
        server.settimeout(1.0)

        self._server = server
        self._stopping.clear()

        def accept_loop():
            while not self._stopping.is_set():
                try:
                    client, address = server.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break

                if not self._inbound_slots.acquire(blocking=False):
                    # Jangan membuat thread baru saat batas tercapai.
                    client.close()
                    continue

                try:
                    worker = threading.Thread(
                        target=self._serve_connection_limited,
                        args=(client, address),
                        name="kopi-p2p-inbound",
                        daemon=True,
                    )
                    worker.start()
                except BaseException:
                    self._inbound_slots.release()
                    client.close()
                    raise

        self._thread = threading.Thread(
            target=accept_loop,
            name="kopi-p2p-accept",
            daemon=True,
        )
        self._thread.start()
        return self

    def close(self):
        """Hentikan server dan seluruh sesi peer keluar secara aman."""
        self._stopping.set()

        with self._outbound_sessions_lock:
            sessions = tuple(self._outbound_sessions.values())

        for transport, _worker in sessions:
            transport.close()

        for _transport, worker in sessions:
            if worker is not threading.current_thread():
                worker.join(timeout=2.0)

        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None

        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False


def connect_and_get_tip(
    host: str,
    port: int,
    *,
    network_id: str,
    peer_id: str,
    timeout: float = 5.0,
):
    """Hubungkan ke peer, handshake, lalu ambil tip. Tidak mengubah chain."""
    import socket

    sock = socket.create_connection((host, port), timeout=timeout)

    try:
        with PeerTransport(sock, timeout=timeout) as transport:
            transport.send({
                "version": PROTOCOL_VERSION,
                "type": "hello",
                "peer_id": peer_id,
                "network_id": network_id,
                "height": 0,
            })

            response = transport.receive()
            if response["type"] == "reject":
                raise ConnectionError(
                    f"Peer menolak koneksi: {response['code']}"
                )
            if response["type"] != "hello":
                raise ConnectionError("Respons handshake tidak valid")
            if response["network_id"] != network_id:
                raise ConnectionError("Network ID peer tidak cocok")

            transport.send({
                "version": PROTOCOL_VERSION,
                "type": "get_tip",
            })
            tip = transport.receive()

            if tip["type"] != "tip":
                raise ConnectionError("Respons tip tidak valid")

            return tip
    except Exception:
        # PeerTransport telah menutup socket setelah masuk context.
        raise



def connect_and_get_block(
    host: str,
    port: int,
    block_hash: str,
    *,
    network_id: str,
    peer_id: str,
    timeout: float = 5.0,
):
    """Ambil satu blok dari peer dan periksa hash pada respons."""
    import socket

    if (
        not isinstance(block_hash, str)
        or len(block_hash) != 64
        or any(c not in "0123456789abcdef" for c in block_hash)
    ):
        raise ValueError("Hash blok tidak valid")

    sock = socket.create_connection((host, port), timeout=timeout)

    with PeerTransport(sock, timeout=timeout) as transport:
        transport.send({
            "version": PROTOCOL_VERSION,
            "type": "hello",
            "peer_id": peer_id,
            "network_id": network_id,
            "height": 0,
        })

        hello = transport.receive()
        if hello["type"] == "reject":
            raise ConnectionError(
                f"Peer menolak koneksi: {hello.get('code', 'UNKNOWN')}"
            )
        if hello["type"] != "hello":
            raise ConnectionError("Respons handshake tidak valid")
        if hello["network_id"] != network_id:
            raise ConnectionError("Network ID peer tidak cocok")

        transport.send({
            "version": PROTOCOL_VERSION,
            "type": "get_block",
            "block_hash": block_hash,
        })
        response = transport.receive()

        if response["type"] == "reject":
            raise LookupError(
                f"Peer menolak permintaan blok: "
                f"{response.get('code', 'UNKNOWN')}"
            )
        if response["type"] != "block":
            raise ConnectionError("Respons blok tidak valid")
        if response["block_hash"] != block_hash:
            raise ValueError("Hash respons tidak cocok dengan permintaan")

        payload = response["payload"]
        if not isinstance(payload, dict):
            raise ValueError("Payload blok tidak valid")

        return payload


def receive_and_accept_block(
    node,
    payload,
    expected_hash: str,
    *,
    max_timestamp: int,
) -> int:
    """Decode payload P2P dan terima blok hanya melalui validasi NodeV2."""
    from src.wire_format_v2 import block_from_wire

    if not isinstance(payload, dict):
        raise ValueError("Payload blok harus berupa dictionary")

    if (
        not isinstance(expected_hash, str)
        or len(expected_hash) != 64
        or any(c not in "0123456789abcdef" for c in expected_hash)
    ):
        raise ValueError("Hash blok yang diharapkan tidak valid")

    if type(max_timestamp) is not int or not 0 <= max_timestamp <= 0xFFFFFFFF:
        raise ValueError("max_timestamp harus berupa uint32")

    # Decoder memeriksa struktur, TXID, transaksi, dan Merkle root.
    block = block_from_wire(payload)

    # Pastikan blok yang didekode adalah blok yang diminta.
    if block.hash_hex() != expected_hash:
        raise ValueError("Hash blok hasil decode tidak cocok")

    if block.transactions is None:
        raise ValueError("Blok tidak membawa transaksi lengkap")

    # Satu-satunya jalur untuk memvalidasi konsensus dan menerapkan state.
    return node.accept_block(
        block,
        max_timestamp=max_timestamp,
    )


def sync_from_peer(
    node,
    host,
    port,
    *,
    peer_id,
    max_timestamp,
    timeout=10.0,
    batch_size=200,
    genesis_outputs=None,
    genesis_config=None,
    persist_path=None,
):
    '''Sinkronisasi peer dengan deteksi prefix dan reorganization.'''
    import socket
    from src.peer_protocol_v2 import MAX_HEIGHT
    from src.chain_v2 import ChainV2
    from src.wire_format_v2 import block_from_wire
    from src.node_reorg_v2_new import reorganize_node

    if type(batch_size) is not int or not 1 <= batch_size <= 200:
        raise ValueError("batch_size harus antara 1 dan 200")

    if not isinstance(peer_id, str) or not peer_id:
        raise ValueError("peer_id tidak valid")

    sock = socket.create_connection((host, port), timeout=timeout)

    try:
        with PeerTransport(sock, timeout=timeout) as transport:

            def send(kind, **fields):
                transport.send({
                    "version": PROTOCOL_VERSION,
                    "type": kind,
                    **fields,
                })

            def receive(expected):
                message = transport.receive()

                if message["type"] == "reject":
                    raise ValueError(
                        f"Peer menolak: {message.get('code', 'UNKNOWN')}"
                    )

                if message["type"] != expected:
                    raise ValueError("Respons peer tidak sesuai")

                return message

            send(
                "hello",
                peer_id=peer_id,
                network_id=node.network_id,
                height=max(0, node.chain.height()),
            )

            hello = receive("hello")

            if hello["network_id"] != node.network_id:
                raise ValueError("Network ID peer berbeda")

            if hello["peer_id"] == peer_id:
                raise ValueError("Peer ID tidak boleh sama")

            def headers_at(start, count):
                send("get_headers", start_height=start, count=count)
                items = receive("headers")["items"]

                if not isinstance(items, list) or len(items) > count:
                    raise ValueError("Respons header tidak valid")

                return items

            def get_block(block_hash):
                send("get_block", block_hash=block_hash)
                response = receive("block")

                if response["block_hash"] != block_hash:
                    raise ValueError("Hash blok respons berbeda")

                return response["payload"]

            send("get_tip")
            tip = receive("tip")

            remote_height = tip["height"]
            remote_hash = tip["block_hash"]
            remote_work_text = tip["chainwork"]

            if (
                type(remote_height) is not int
                or not 0 <= remote_height <= MAX_HEIGHT
                or not isinstance(remote_hash, str)
                or len(remote_hash) != 64
                or any(c not in "0123456789abcdef" for c in remote_hash)
                or not isinstance(remote_work_text, str)
                or not remote_work_text.isdigit()
            ):
                raise ValueError("Tip peer tidak valid")

            remote_work = int(remote_work_text)
            local_blocks = list(node.chain.blocks)
            local_height = node.chain.height()

            if local_blocks:
                local_height = local_blocks[-1].height
                local_hash = local_blocks[-1].hash_hex()
            else:
                # Node baru: belum mempunyai blok lokal.
                local_hash = "0" * 64

            if remote_hash == "0" * 64 and remote_work == 0:
                return 0

            if local_blocks:
                genesis = headers_at(0, 1)

                if (
                    len(genesis) != 1
                    or genesis[0]["height"] != 0
                    or genesis[0]["block_hash"]
                    != local_blocks[0].hash_hex()
                ):
                    raise ValueError("Genesis peer berbeda")

            if remote_height == local_height and remote_hash == local_hash:
                if remote_work != int(node.chain.chainwork()):
                    raise ValueError("Chainwork tip tidak cocok")
                return 0

            if not local_blocks:
                # Node kosong berbagi prefix awal berupa parent nol.
                shared_prefix = True
            else:
                probe_height = min(local_height, remote_height)
                probe = headers_at(probe_height, 1)

                if (
                    len(probe) != 1
                    or probe[0]["height"] != probe_height
                ):
                    raise ValueError("Header pembanding tidak valid")

                shared_prefix = (
                    probe[0]["block_hash"]
                    == local_blocks[probe_height].hash_hex()
                )

            if shared_prefix:
                if remote_height <= local_height:
                    return 0

                accepted = 0
                height = local_height + 1

                while height <= remote_height:
                    batch = headers_at(
                        height,
                        min(batch_size, remote_height - height + 1),
                    )

                    if not batch:
                        raise ValueError("Batch header kosong")

                    for header in batch:
                        current_tip = node.chain.tip()
                        expected_previous = (
                            current_tip.hash_hex()
                            if current_tip is not None
                            else "0" * 64
                        )

                        if (
                            header["height"] != height
                            or header["previous_hash"] != expected_previous
                        ):
                            raise ValueError("Urutan header tidak valid")

                        receive_and_accept_block(
                            node,
                            get_block(header["block_hash"]),
                            header["block_hash"],
                            max_timestamp=max_timestamp,
                        )

                        if (
                            node.chain.height() != height
                            or node.chain.tip().hash_hex()
                            != header["block_hash"]
                        ):
                            raise ValueError("Blok gagal menjadi tip")

                        accepted += 1
                        height += 1

                if (
                    node.chain.tip().hash_hex() != remote_hash
                    or int(node.chain.chainwork()) != remote_work
                ):
                    raise ValueError("Tip akhir tidak cocok")

                return accepted

            if genesis_config is None or genesis_outputs is None:
                raise ValueError(
                    "Fork terdeteksi. Diperlukan genesis_config dan "
                    "genesis_outputs untuk reorganization."
                )

            candidate = ChainV2(
                pow_limit_bits=node.chain.pow_limit_bits,
                initial_bits=node.chain.initial_bits,
            )

            candidate.blocks = [local_blocks[0]]
            height = 1

            while height <= remote_height:
                batch = headers_at(
                    height,
                    min(batch_size, remote_height - height + 1),
                )

                if not batch:
                    raise ValueError("Header fork kosong")

                for header in batch:
                    if (
                        header["height"] != height
                        or header["previous_hash"]
                        != candidate.tip().hash_hex()
                    ):
                        raise ValueError("Rangkaian header fork tidak valid")

                    block = block_from_wire(
                        get_block(header["block_hash"])
                    )

                    if block.hash_hex() != header["block_hash"]:
                        raise ValueError("Hash blok fork tidak cocok")

                    candidate.add_block(
                        block,
                        max_timestamp=max_timestamp,
                    )

                    height += 1

            if (
                candidate.tip().hash_hex() != remote_hash
                or int(candidate.chainwork()) != remote_work
            ):
                raise ValueError("Tip atau chainwork kandidat tidak cocok")

            active_chain, _ = reorganize_node(
                node,
                [node.chain, candidate],
                genesis_outputs,
                genesis_config=genesis_config,
            )

            if active_chain.tip().hash_hex() == remote_hash:
                if persist_path is not None:
                    from src.storage_v2 import save_chain

                    with node._lock:
                        save_chain(node.chain, persist_path)

                return max(0, remote_height - local_height)

            return 0

    finally:
        sock.close()


def fetch_and_accept_block(
    node,
    host: str,
    port: int,
    block_hash: str,
    *,
    peer_id: str,
    max_timestamp: int,
    timeout: float = 5.0,
) -> int:
    """Ambil satu blok dari peer lalu validasi sebelum commit state."""
    payload = connect_and_get_block(
        host,
        port,
        block_hash,
        network_id=node.network_id,
        peer_id=peer_id,
        timeout=timeout,
    )

    return receive_and_accept_block(
        node,
        payload,
        block_hash,
        max_timestamp=max_timestamp,
    )
