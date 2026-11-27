"""MCP surface: generated from the registry, same JSON as the CLI, errors carry the fix."""

import asyncio
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from kinetix import mcp_server
from kinetix.capabilities import CAPABILITIES, call, native_path


def test_tools_are_exactly_the_registry() -> None:
    async def names() -> set[str]:
        async with Client(mcp_server.build()) as client:
            return {tool.name for tool in (await client.list_tools()).tools}

    assert asyncio.run(names()) == {capability.name for capability in CAPABILITIES}


def test_tool_result_equals_library_call(clip: Path) -> None:
    async def probe() -> dict[str, object]:
        async with Client(mcp_server.build()) as client:
            result = await client.call_tool("probe", {"src": str(clip)})
            assert not result.is_error
            return dict(result.structured_content or {})

    assert asyncio.run(probe()) == call(CAPABILITIES[0], src=str(clip))


def test_tool_error_reaches_the_agent_with_its_fix() -> None:
    async def failing() -> str:
        async with Client(mcp_server.build()) as client:
            result = await client.call_tool("probe", {"src": "nope.mp4"})
            assert result.is_error
            return str(result.content)

    message = asyncio.run(failing())
    assert "no such file" in message and "fix:" in message


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _status(port: int, host: str, token: str) -> int:
    """One raw POST to /mcp: no client library, no browser between us and the door."""
    lines = ["POST /mcp HTTP/1.1", f"Host: {host}", "Content-Type: application/json",
             "Accept: application/json, text/event-stream", "Content-Length: 2"]  # fmt: skip
    lines += [f"Authorization: Bearer {token}"] if token else []
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n{}").encode())
        return int(sock.recv(64).split(b" ")[1])


@pytest.mark.slow
def test_streamable_http_transport_serves_the_same_tools_behind_its_token() -> None:
    """ADR-111: a web page (or a rebound name) reaching the port gets nothing without the
    token and the server's own Host."""
    port = _free_port()
    command = [sys.executable, "-m", "kinetix.cli", "mcp", "--http", "--port", str(port)]
    server = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    token = mcp_server.http_token()

    async def names() -> set[str]:
        headers = {"Authorization": f"Bearer {token}"}
        async with (
            httpx2.AsyncClient(headers=headers) as http,
            Client(streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=http)) as c,
        ):
            return {tool.name for tool in (await c.list_tools()).tools}

    try:
        deadline = time.monotonic() + 30
        while True:  # wait for the listener rather than guessing a start-up delay
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                assert server.poll() is None, "mcp server exited during start-up"
                assert time.monotonic() < deadline, "mcp server did not start listening"
        assert _status(port, f"127.0.0.1:{port}", "") == 401
        assert _status(port, f"127.0.0.1:{port}", "0" * 32) == 401
        assert _status(port, f"rebind.test:{port}", token) == 421
        assert asyncio.run(names()) == {capability.name for capability in CAPABILITIES}
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.mark.skipif(sys.platform != "win32", reason="MSYS paths only exist on Windows")
def test_a_git_bash_path_reaches_the_capability_as_the_windows_path(clip: Path) -> None:
    resolved = clip.resolve()
    msys = f"/{resolved.drive[0].lower()}{resolved.as_posix()[2:]}"  # /c/Users/.../clip.mp4
    assert native_path(msys) == resolved.as_posix()
    assert call(CAPABILITIES[0], src=msys) == call(CAPABILITIES[0], src=str(clip))
    assert native_path("/zz/not-a-drive") == "/zz/not-a-drive", "only drives that exist"
    assert native_path("relative/clip.mp4") == "relative/clip.mp4"
