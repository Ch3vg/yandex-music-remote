import asyncio
import json
import socket

from ym_remote.net.discovery import DISCOVER_MAGIC, DiscoveryServer, discovery_payload, is_discover_request


def test_discover_request_accepts_only_magic():
    assert is_discover_request(DISCOVER_MAGIC) is True
    assert is_discover_request(b"  YMREMOTE discover\n") is True
    assert is_discover_request(b"hello") is False


def test_discovery_payload_marks_service():
    payload = json.loads(
        discovery_payload(
            {
                "chosen": "192.168.1.10",
                "port": 8002,
                "all": ["192.168.1.10"],
                "url": "http://192.168.1.10:8002/",
            }
        )
    )
    assert payload["service"] == "ym-remote"
    assert payload["port"] == 8002


def test_discovery_server_replies_to_magic_only():
    info = {
        "chosen": "192.168.1.10",
        "port": 8002,
        "all": ["192.168.1.10"],
        "url": "http://192.168.1.10:8002/",
    }

    async def run() -> None:
        server = DiscoveryServer(lambda: info, port=0)
        await server.start()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setblocking(False)
        loop = asyncio.get_running_loop()
        try:
            sock.sendto(b"noise", ("127.0.0.1", server.port))
            sock.sendto(DISCOVER_MAGIC, ("127.0.0.1", server.port))
            data, _addr = await asyncio.wait_for(loop.sock_recvfrom(sock, 4096), 1)
        finally:
            sock.close()
            server.stop()
        reply = json.loads(data.decode("utf-8"))
        assert reply["service"] == "ym-remote"
        assert reply["chosen"] == "192.168.1.10"
        assert reply["port"] == 8002

    asyncio.run(run())
