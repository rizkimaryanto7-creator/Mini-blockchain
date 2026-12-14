"""Transport TCP V2 dengan framing, batas ukuran, dan timeout."""

import math
import select
import socket
import struct
import threading
import time

from src.peer_protocol_v2 import (
    MAX_MESSAGE_BYTES,
    decode_message,
    encode_message,
)

_HEADER_SIZE = 4


class PeerTransport:
    """Kirim dan terima pesan protokol V2 melalui socket TCP."""

    def __init__(self, sock, *, timeout=10.0):
        if not isinstance(sock, socket.socket):
            raise TypeError("sock harus berupa socket")
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout harus berupa angka positif")

        self._socket = sock
        self._timeout = float(timeout)
        self._socket.settimeout(self._timeout)
        self._send_lock = threading.Lock()
        self._recv_lock = threading.Lock()
        self._closed = False
        self._state_lock = threading.Lock()

    def _recv_exact(self, size, deadline):
        """Baca tepat sejumlah byte sebelum deadline total tercapai."""
        chunks = bytearray()

        while len(chunks) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise socket.timeout("Deadline total penerimaan frame habis")

            readable, _, _ = select.select(
                [self._socket], [], [], remaining
            )
            if not readable:
                raise socket.timeout("Deadline total penerimaan frame habis")

            part = self._socket.recv(size - len(chunks))
            if not part:
                raise ConnectionError(
                    "Peer menutup koneksi sebelum frame lengkap"
                )
            chunks.extend(part)

        return bytes(chunks)

    def send(self, message):
        """Validasi, encode, lalu kirim satu frame dengan prefix uint32."""
        payload = encode_message(message)

        if not payload or len(payload) > MAX_MESSAGE_BYTES:
            raise ValueError("Ukuran payload tidak valid")

        frame = struct.pack("!I", len(payload)) + payload

        with self._send_lock:
            with self._state_lock:
                if self._closed:
                    raise ConnectionError("Transport sudah ditutup")
            self._socket.sendall(frame)

    def receive(self):
        """Terima satu frame TCP dan validasi pesan protokolnya."""
        with self._recv_lock:
            with self._state_lock:
                if self._closed:
                    raise ConnectionError("Transport sudah ditutup")

            # Satu deadline untuk header dan seluruh payload.
            deadline = time.monotonic() + self._timeout
            header = self._recv_exact(_HEADER_SIZE, deadline)
            (length,) = struct.unpack("!I", header)

            if length == 0 or length > MAX_MESSAGE_BYTES:
                self.close()
                raise ValueError("Panjang frame tidak valid")

            payload = self._recv_exact(length, deadline)
            return decode_message(payload)

    def close(self):
        """Tutup transport secara idempoten."""
        with self._state_lock:
            if self._closed:
                return
            self._closed = True

        try:
            self._socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        finally:
            self._socket.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False
