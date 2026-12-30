"""UDP-ответчик автопоиска пульта в локальной сети."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

DISCOVERY_PORT = 47832
DISCOVER_MAGIC = b"YMREMOTE discover"


def is_discover_request(data: bytes) -> bool:
    return data.strip() == DISCOVER_MAGIC


def discovery_payload(info: dict) -> bytes:
    body = dict(info)
    body["service"] = "ym-remote"
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


class DiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, info_provider: Callable[[], dict]) -> None:
        self._info_provider = info_provider
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if self.transport is None or not is_discover_request(data):
            return
        try:
            payload = discovery_payload(self._info_provider())
        except Exception:
            return
        self.transport.sendto(payload, addr)


class DiscoveryServer:
    def __init__(
        self,
        info_provider: Callable[[], dict],
        *,
        port: int = DISCOVERY_PORT,
    ) -> None:
        self._info_provider = info_provider
        self.port = port
        self._transport: asyncio.DatagramTransport | None = None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        transport, _protocol = await loop.create_datagram_endpoint(
            lambda: DiscoveryProtocol(self._info_provider),
            local_addr=("0.0.0.0", self.port),
            allow_broadcast=True,
        )
        self._transport = transport
        sockname = transport.get_extra_info("sockname")
        if isinstance(sockname, tuple) and sockname:
            self.port = int(sockname[1])

    def stop(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None
