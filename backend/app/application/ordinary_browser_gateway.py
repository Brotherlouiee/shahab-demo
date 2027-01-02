"""Host-owned Unix CONNECT gateway for isolated ordinary browser workers.

This is a TLS byte transport, NOT URL-level browser authority. A real Host
must independently admit every CDP request, redirect and resource before
I/O. CONNECT cannot inspect HTTP/2 streams. No lease can be issued without a
trusted Host authority reserving a signed, request-specific wire budget.
The transport never decrypts TLS, cookies or session data. No logs contain
the opaque launch credential, URLs, or raw socket data.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import select
import socket
import stat
import struct
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

_PROTOCOL = "shahab-ordinary-connect-v1"
_LIMIT = 16384  # bounded local protocol frame; never a source/request budget
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_BAD_SUFFIXES = {"localhost", "local", "internal", "localdomain", "test", "invalid", "onion", "lan"}


class GatewayDenied(ValueError):
    """Data-free rejection; never includes credentials or URL."""

    def __init__(self, code="ordinary_browser_gateway_denied"):
        super().__init__(code)


def _check(condition):
    if not condition:
        raise GatewayDenied()


def _host(value):
    if not isinstance(value, str) or not _HOST.fullmatch(value):
        return False
    labels = value.split(".")
    return (
        len(labels) > 1
        and all(x and not x.startswith("-") and not x.endswith("-") for x in labels)
        and labels[-1].isalpha()
        and labels[-1] not in _BAD_SUFFIXES
    )


def _public_pin(value):
    try:
        ip = ipaddress.ip_address(value)
        return (
            isinstance(value, str)
            and "%" not in value
            and ip.is_global
            and not (
                ip.is_multicast
                or ip.is_reserved
                or ip.is_private
                or ip.is_link_local
                or ip.is_loopback
                or ip.is_unspecified
                or getattr(ip, "is_site_local", False)
                or getattr(ip, "ipv4_mapped", None) is not None
            )
        )
    except (ValueError, TypeError):
        return False


def _number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _ident(value):
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True, slots=True, repr=False)
class ConnectAdmission:
    """Host-only, not a public tool argument.

    request_id identifies prior independent CDP pre-dispatch authorization.
    max_wire_bytes is signed/reserved transport quota INCLUDING TLS overhead;
    never inferred from HTTP response body quota. Scope and budget are
    checked again by HostConnectAuthority, not by trusting this data object.
    """

    context_id: str
    authority_sha256: str
    request_id: str
    host: str
    pinned_public_ip: str
    expires_at: float
    max_wire_bytes: int


class HostConnectAuthority(Protocol):
    """Production implementation must own actual C02/SessionV2 ledger.

    This transport won't create a pass from caller-declared flags. A missing
    implementation means deny. The Host independently verifies that a
    particular admitted CDP request and the browser namespace/worker identity
    are authorized. Ongoing per-request CDP accounting remains mandatory.
    """

    def reserve_connect(self, admission: ConnectAdmission) -> object:
        """Atomically reserve independent wire budget; reject absent grant."""
        ...

    def record_connected(self, reservation: object, *, actual_ip: str) -> None:
        """Record verified pinned socket peer before relaying bytes."""
        ...

    def settle_connect(
        self, reservation: object, *, sent_wire_bytes: int, received_wire_bytes: int, outcome: str
    ) -> None:
        """Settle once, independent of HTTP body-byte accounting."""
        ...


@dataclass(frozen=True, slots=True, repr=False)
class GatewayLease:
    lease_id: str
    host: str
    pinned_public_ip: str
    expires_at: float


@dataclass(slots=True, repr=False)
class _Reservation:
    lease: GatewayLease
    admission: ConnectAdmission
    accounting: object
    settled: bool = False
    peer_verified: bool = False


class GatewaySession:
    """One Host-controlled signed context. No network occurs in this class."""

    def __init__(
        self,
        *,
        context_id: str,
        authority_sha256: str,
        worker_uid: int,
        expires_at: float,
        authority: HostConnectAuthority | None,
        transport_host: str | None = None,
        transport_public_ip: str | None = None,
        clock=time.time,
    ):
        _check(
            _ident(context_id)
            and isinstance(authority_sha256, str)
            and bool(_SHA.fullmatch(authority_sha256))
            and type(worker_uid) is int
            and worker_uid > 0
            and _number(expires_at)
            and callable(clock)
            and (
                (transport_host is None and transport_public_ip is None)
                or (_host(transport_host) and _public_pin(transport_public_ip))
            )
        )
        self._context = context_id
        self._authority_hash = authority_sha256
        self._uid = worker_uid
        self._expires = expires_at
        self._authority = authority
        self._transport_host = transport_host
        self._transport_public_ip = transport_public_ip
        self._clock = clock
        self._launch_secret = secrets.token_urlsafe(32)
        self._lock = threading.RLock()
        self._pending: dict[str, _Reservation] = {}
        self._active: dict[str, _Reservation] = {}
        self._seen_requests: set[str] = set()
        self._closed = False

    def __repr__(self):
        return "<GatewaySession redacted>"

    def __reduce_ex__(self, protocol):
        raise TypeError("ordinary_browser_gateway_not_serializable")

    @property
    def context_id(self):
        return self._context

    def worker_launch_secret(self) -> str:
        """Trusted launch control only; never log or send to browser/agent."""
        with self._lock:
            self._require_active()
            _check(
                self._authority is not None
                and self._transport_host is not None
                and self._transport_public_ip is not None
            )
            return self._launch_secret

    @property
    def expected_uid(self) -> int:
        return self._uid

    def remaining(self, lease: GatewayLease | None = None) -> float:
        now = self._clock()
        if not _number(now):
            return 0
        return max(0, min(self._expires, lease.expires_at if lease else self._expires) - now)

    def _require_active(self):
        _check(not self._closed and self.remaining() > 0)

    def issue_lease(self, admission: ConnectAdmission) -> GatewayLease:
        """Host-only API; never callable over the worker transport socket."""
        with self._lock:
            self._require_active()
            authority = self._authority
            if authority is None:
                raise GatewayDenied()
            _check(
                self._transport_host is not None
                and self._transport_public_ip is not None
                and type(admission) is ConnectAdmission
                and admission.host == self._transport_host
                and admission.pinned_public_ip == self._transport_public_ip
                and admission.context_id == self._context
                and admission.authority_sha256 == self._authority_hash
                and _ident(admission.request_id)
                and admission.request_id not in self._seen_requests
                and _host(admission.host)
                and _public_pin(admission.pinned_public_ip)
                and _number(admission.expires_at)
                and 0 < admission.expires_at - self._clock()
                and admission.expires_at <= self._expires
                and type(admission.max_wire_bytes) is int
                and admission.max_wire_bytes > 0
            )
            # Burn exact request identity before reservation; no ambiguity replay.
            self._seen_requests.add(admission.request_id)
            try:
                accounting = authority.reserve_connect(admission)
            except Exception:
                raise GatewayDenied() from None
            _check(accounting is not None and type(accounting) is not bool)
            lease_id = secrets.token_urlsafe(32)
            if lease_id in self._pending or lease_id in self._active:
                authority.settle_connect(accounting, sent_wire_bytes=0, received_wire_bytes=0, outcome="denied")
                raise GatewayDenied()
            lease = GatewayLease(lease_id, admission.host, admission.pinned_public_ip, admission.expires_at)
            self._pending[lease.lease_id] = _Reservation(lease, admission, accounting)
            return lease

    def acquire(self, *, uid: int, context_id: str, secret: str, lease_id: str, host: str) -> _Reservation:
        """Wire handshake; no way to mint grants here. Burns one exact lease."""
        with self._lock:
            self._require_active()
            _check(
                type(uid) is int
                and uid == self._uid
                and context_id == self._context
                and isinstance(secret, str)
                and hmac.compare_digest(secret, self._launch_secret)
                and isinstance(lease_id, str)
                and isinstance(host, str)
            )
            row = self._pending.pop(lease_id, None)
            if row is None:
                raise GatewayDenied()
            if host != row.lease.host or self.remaining(row.lease) <= 0:
                self._settle(row, 0, 0, "denied")
                raise GatewayDenied()
            self._active[lease_id] = row
            return row

    def stream_allowed(self, row: _Reservation) -> bool:
        with self._lock:
            return (
                not self._closed
                and self.remaining(row.lease) > 0
                and self._active.get(row.lease.lease_id) is row
                and not row.settled
            )

    def record_connected(self, row: _Reservation, actual_ip: str) -> None:
        with self._lock:
            authority = self._authority
            if authority is None:
                raise GatewayDenied()
            _check(
                self.stream_allowed(row)
                and not row.peer_verified
                and _public_pin(actual_ip)
                and ipaddress.ip_address(actual_ip) == ipaddress.ip_address(row.lease.pinned_public_ip)
            )
            try:
                authority.record_connected(row.accounting, actual_ip=actual_ip)
            except Exception:
                self._closed = True
                raise GatewayDenied("ordinary_browser_gateway_peer_unverified") from None
            row.peer_verified = True

    def _settle(self, row, sent, received, outcome):
        if row.settled:
            return
        row.settled = True
        self._active.pop(row.lease.lease_id, None)
        if self._authority is not None:
            try:
                self._authority.settle_connect(
                    row.accounting, sent_wire_bytes=sent, received_wire_bytes=received, outcome=outcome
                )
            except Exception:
                # Failed authority settlement permanently disables this context.
                self._closed = True
                raise GatewayDenied("ordinary_browser_gateway_settlement_failed") from None

    def settle(self, row: _Reservation, *, sent: int, received: int, outcome: str):
        with self._lock:
            _check(type(row) is _Reservation)
            if row.settled:
                return
            _check(self._active.get(row.lease.lease_id) is row)
            _check(
                (sent == received == 0 or row.peer_verified)
                and type(sent) is int
                and type(received) is int
                and min(sent, received) >= 0
                and sent + received <= row.admission.max_wire_bytes
                and outcome in {"complete", "denied", "expired", "closed", "transport_error", "wire_budget_exhausted"}
            )
            self._settle(row, sent, received, outcome)

    def close(self):
        """Revoke grants; gateway closes active socket legs and then settles."""
        with self._lock:
            self._closed = True
            pending = tuple(self._pending.values())
            self._pending.clear()
            self._launch_secret = ""
            errors = False
            for row in pending:
                try:
                    self._settle(row, 0, 0, "closed")
                except GatewayDenied:
                    errors = True
            if errors:
                raise GatewayDenied("ordinary_browser_gateway_settlement_failed")


def _read_frame(sock):
    data = bytearray()
    while len(data) < _LIMIT:
        chunk = sock.recv(1)
        if not chunk:
            raise GatewayDenied()
        if chunk == b"\n":
            try:

                def unique(pairs):
                    result = {}
                    for key, value in pairs:
                        if key in result:
                            raise GatewayDenied()
                        result[key] = value
                    return result

                return json.loads(data.decode("utf-8"), object_pairs_hook=unique)
            except (UnicodeError, ValueError):
                raise GatewayDenied() from None
        data.extend(chunk)
    raise GatewayDenied()


def _peer_uid(sock):
    if not sys.platform.startswith("linux") or not hasattr(socket, "SO_PEERCRED"):
        raise GatewayDenied("ordinary_browser_unix_gateway_unavailable")
    return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def _connect_pinned(ip_text, timeout, on_open):
    """No DNS or host fallback; TLS bytes are never terminated here."""
    _check(_public_pin(ip_text))
    ip = ipaddress.ip_address(ip_text)
    remote = socket.socket(socket.AF_INET if ip.version == 4 else socket.AF_INET6, socket.SOCK_STREAM)
    try:
        on_open(remote)
        remote.settimeout(timeout)
        remote.connect((str(ip), 443) if ip.version == 4 else (str(ip), 443, 0, 0))
        peer = ipaddress.ip_address(remote.getpeername()[0])
        _check(peer == ip and _public_pin(str(peer)))
        return remote
    except Exception:
        remote.close()
        raise GatewayDenied() from None


class UnixConnectGateway:
    """Real Linux AF_UNIX TLS-passthrough stream endpoint, deny-by-default.

    Launch this inside the Host, in a mode-0700 private directory owned by the
    non-root mapped worker UID. Bind mount exactly that socket to the worker.
    No untrusted socket caller can install leases. No browser exposed TCP port.
    """

    def __init__(self, path: Path, session: GatewaySession, *, connector=_connect_pinned):
        if not sys.platform.startswith("linux") or not hasattr(socket, "SO_PEERCRED"):
            raise GatewayDenied("ordinary_browser_unix_gateway_unavailable")
        _check(type(session) is GatewaySession and isinstance(path, Path) and path.is_absolute())
        self._path, self._session, self._connector = path, session, connector
        self._listener: socket.socket | None = None
        self._socket_inode: tuple[int, int] | None = None
        self._lock = threading.RLock()
        self._stopped = threading.Event()
        self._sockets: set[socket.socket] = set()
        self._threads: set[threading.Thread] = set()
        self._fatal = threading.Event()

    def start(self):
        with self._lock:
            _check(
                self._listener is None
                and not self._stopped.is_set()
                and not self._path.exists()
                and not self._path.is_symlink()
            )
            parent = self._path.parent
            st = parent.stat()
            _check(
                parent.resolve() == parent
                and parent.is_dir()
                and st.st_uid == self._session.expected_uid
                and st.st_mode & 0o077 == 0
                and os.geteuid() == self._session.expected_uid
            )
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                listener.bind(str(self._path))
                os.chmod(self._path, 0o600)
                entry = self._path.lstat()
                _check(stat.S_ISSOCK(entry.st_mode) and entry.st_uid == self._session.expected_uid)
                self._socket_inode = (entry.st_dev, entry.st_ino)
                listener.listen()
                listener.settimeout(0.2)
            except Exception:
                listener.close()
                raise GatewayDenied("ordinary_browser_unix_gateway_unavailable") from None
            self._listener = listener
            thread = threading.Thread(target=self._accept, daemon=True)
            self._threads.add(thread)
            thread.start()

    def _accept(self):
        try:
            while not self._stopped.is_set() and self._session.remaining() > 0:
                try:
                    listener = self._listener
                    if listener is None:
                        break
                    local, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                with self._lock:
                    if self._stopped.is_set() or self._fatal.is_set():
                        local.close()
                        continue
                    self._sockets.add(local)
                    thread = threading.Thread(target=self._serve, args=(local,), daemon=True)
                    self._threads.add(thread)
                    thread.start()
        finally:
            # Inactive grant expiry closes all stream legs and unused leases.
            if self._session.remaining() <= 0:
                self._stop_streams()
                try:
                    self._session.close()
                except GatewayDenied:
                    self._fatal.set()
            with self._lock:
                self._threads.discard(threading.current_thread())

    def _serve(self, local):
        remote: socket.socket | None = None
        row: _Reservation | None = None
        sent = received = 0
        outcome = "denied"
        try:
            _check(not self._stopped.is_set() and not self._fatal.is_set())
            local.settimeout(max(0.001, self._session.remaining()))
            uid = _peer_uid(local)
            frame = _read_frame(local)
            _check(
                isinstance(frame, dict)
                and set(frame) == {"protocol", "context_id", "secret", "lease_id", "host"}
                and frame["protocol"] == _PROTOCOL
            )
            row = self._session.acquire(
                uid=uid,
                context_id=frame["context_id"],
                secret=frame["secret"],
                lease_id=frame["lease_id"],
                host=frame["host"],
            )
            _check(not self._stopped.is_set() and self._session.stream_allowed(row))

            # Only after lease acquisition do actual Host-pinned bytes connect.
            def on_open(channel):
                nonlocal remote
                with self._lock:
                    _check(remote is None and not self._stopped.is_set() and self._session.stream_allowed(row))
                    remote = channel
                    self._sockets.add(channel)

            connected = self._connector(row.lease.pinned_public_ip, self._session.remaining(row.lease), on_open)
            if (
                remote is None
                or connected is not remote
                or not self._session.stream_allowed(row)
                or self._stopped.is_set()
            ):
                raise GatewayDenied()
            peer_ip = remote.getpeername()[0]
            _check(ipaddress.ip_address(peer_ip) == ipaddress.ip_address(row.lease.pinned_public_ip))
            self._session.record_connected(row, peer_ip)
            local.sendall(b"OK\n")
            outcome = "complete"
            while self._session.stream_allowed(row) and not self._stopped.is_set():
                remaining = self._session.remaining(row.lease)
                budget = row.admission.max_wire_bytes - sent - received
                if budget <= 0:
                    outcome = "wire_budget_exhausted"
                    break
                ready, _, _ = select.select([local, remote], [], [], min(0.2, remaining))
                for src in ready:
                    _check(self._session.stream_allowed(row) and not self._stopped.is_set())
                    budget = row.admission.max_wire_bytes - sent - received
                    if budget <= 0:
                        outcome = "wire_budget_exhausted"
                        break
                    src.settimeout(max(0.001, self._session.remaining(row.lease)))
                    chunk = src.recv(min(65536, budget))
                    if not chunk:
                        return
                    if src is local:
                        sent += len(chunk)
                        dst = remote
                    else:
                        received += len(chunk)
                        dst = local
                    _check(self._session.stream_allowed(row) and not self._stopped.is_set())
                    dst.settimeout(max(0.001, self._session.remaining(row.lease)))
                    dst.sendall(chunk)
            if outcome == "complete" and not self._session.stream_allowed(row):
                outcome = "expired" if not self._stopped.is_set() else "closed"
        except Exception:
            if row is not None:
                outcome = "closed" if self._stopped.is_set() else "transport_error"
            else:
                try:
                    local.sendall(b"DENIED\n")
                except OSError:
                    pass
        finally:
            for stream in (local, remote):
                if stream is not None:
                    try:
                        stream.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    stream.close()
                    with self._lock:
                        self._sockets.discard(stream)
            if row is not None:
                try:
                    self._session.settle(row, sent=sent, received=received, outcome=outcome)
                except GatewayDenied:
                    self._fatal.set()
                    self._stop_streams()
            with self._lock:
                self._threads.discard(threading.current_thread())

    def _stop_streams(self):
        self._stopped.set()
        with self._lock:
            if self._listener is not None:
                self._listener.close()
            for stream in tuple(self._sockets):
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                stream.close()

    def close(self):
        self._stop_streams()
        failed = False
        try:
            self._session.close()
        except GatewayDenied:
            failed = True
        with self._lock:
            threads = tuple(self._threads)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(timeout=max(0.01, self._session.remaining()))
        # Unlink only the original socket inode; an unrelated replacement is
        # never removed even after settlement failure or expiry.
        if self._socket_inode is not None:
            try:
                entry = self._path.lstat()
                if stat.S_ISSOCK(entry.st_mode) and (entry.st_dev, entry.st_ino) == self._socket_inode:
                    self._path.unlink()
            except FileNotFoundError:
                pass
        _check(
            not failed and not any(thread.is_alive() for thread in threads if thread is not threading.current_thread())
        )
