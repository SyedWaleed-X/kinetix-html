"""MCP surface: generated from the registry, same JSON as the CLI, errors carry the fix."""

import asyncio
import importlib.util
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from kinetix import mcp_auth, mcp_server
from kinetix.capabilities import CAPABILITIES, call, native_path
from kinetix.errors import KinetixError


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
    assert "no such file" in message and '"fix"' in message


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


def _mcp_call():
    spec = importlib.util.spec_from_file_location("mcp_call", ROOT / "bench" / "mcp_call.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.slow
def test_streamable_http_transport_serves_the_same_tools_behind_its_token(clip: Path) -> None:
    """ADR-111: a web page (or a rebound name) reaching the port gets nothing without the
    token and the server's own Host. V11-08: the header Claude Code's `.mcp.json` helper
    prints opens the door, and a batch through one session equals the calls one by one."""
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
        helper = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
        command = helper["mcpServers"]["kinetix"]["headersHelper"].split()
        assert command[-3:] == ["python", "-m", "kinetix.mcp_auth"]
        printed = subprocess.run([sys.executable, *command[-2:]], capture_output=True, check=True)
        assert (
            json.loads(printed.stdout) == mcp_auth.headers() == {"Authorization": f"Bearer {token}"}
        )
        run, url = _mcp_call().run_calls, f"http://127.0.0.1:{port}/mcp"
        src = str(clip)
        calls = [("probe", {"src": src}), ("inspect_frames", {"src": src, "frames": "0"}),
                 ("probe", {"src": "missing.mp4"})]  # fmt: skip
        batch = asyncio.run(run(url, calls))
        alone = [asyncio.run(run(url, [one]))[0] for one in calls]
        keys = ("tool", "error", "text", "structured")
        assert [[r[k] for k in keys] for r in batch] == [[r[k] for k in keys] for r in alone]
        assert [r["error"] for r in batch] == [False, False, True]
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


def test_every_tool_error_is_message_and_fix() -> None:
    """V11-08b: the SDK's refusals (a missing argument, an unknown tool) and the capability's
    own errors arrive as the same {message, fix} object, as data and as the text."""

    async def errors() -> list[dict[str, object]]:
        async with Client(mcp_server.build()) as client:
            calls = [("probe", {"src": "nope.mp4"}), ("probe", {}), ("nosuch", {})]
            results = [await client.call_tool(name, args) for name, args in calls]
            assert all(r.is_error for r in results)
            return [dict(r.structured_content or {}) for r in results]

    missing, schema, unknown = asyncio.run(errors())
    for body in (missing, schema, unknown):
        assert set(body) == {"message", "fix"} and body["message"] and body["fix"]
    assert "no such file" in str(missing["message"])
    assert "src" in str(schema["message"]) and "--describe probe" in str(schema["fix"])
    assert "export" in str(unknown["fix"]), "an unknown tool's fix names the real tools"


def test_an_os_error_inside_a_capability_names_its_file() -> None:
    """Before V11-08b the SDK swallowed any non-Kinetix exception: the agent read only
    "Error executing tool export" for a locked out.mp4."""
    from kinetix.capabilities import Capability

    def locked(src: str) -> None:
        raise PermissionError(13, "Access is denied", src)

    result = mcp_server._tool(Capability("locked", locked))(src="C:/edits/out.mp4")
    body = dict(result.structured_content or {})
    assert result.is_error and "C:/edits/out.mp4" in str(body["message"])
    assert "close C:/edits/out.mp4" in str(body["fix"])
    first = result.content[0]
    assert isinstance(first, TextContent) and json.loads(first.text) == body


@pytest.mark.skipif(sys.platform != "win32", reason="an open file blocks a replace on Windows")
def test_a_file_held_open_is_named_not_access_denied(tmp_path: Path) -> None:
    from kinetix import cache
    from kinetix.errors import KinetixError

    final = tmp_path / "out.mp4"
    final.write_bytes(b"old")
    # A player holding the file open:
    with final.open("rb"), pytest.raises(KinetixError) as raised, cache.atomic_output(final) as tmp:
        tmp.write_bytes(b"new")
    assert str(final) in str(raised.value) and "out.mp4" in raised.value.fix
    assert final.read_bytes() == b"old" and list(tmp_path.iterdir()) == [final]


def test_tools_list_order_is_the_registry_order_every_time() -> None:
    """V11-08b item 7: tools/list is part of every agent's cached prompt prefix; a reorder
    between two server starts would miss the client's prompt cache on every turn."""

    async def listed() -> list[dict[str, object]]:
        async with Client(mcp_server.build()) as client:
            return [tool.model_dump() for tool in (await client.list_tools()).tools]

    once, again = asyncio.run(listed()), asyncio.run(listed())
    assert json.dumps(once) == json.dumps(again), "same bytes: names, schemas, key order"
    first = [str(tool["name"]) for tool in once]
    assert first == [capability.name for capability in CAPABILITIES]
    assert first[:3] == ["probe", "analyze", "ingest"], "a new tool goes at the end"


def test_a_sheet_comes_back_inline_as_the_same_png(clip: Path) -> None:
    """V11-08b item 11: no Read turn after a look. The image content is the file's bytes."""
    import base64

    async def look() -> tuple[dict[str, object], list[bytes]]:
        async with Client(mcp_server.build()) as client:
            result = await client.call_tool(
                "inspect_frames", {"src": str(clip), "frames": "0-60:20"}
            )
            images = [base64.b64decode(c.data) for c in result.content if c.type == "image"]
            return dict(result.structured_content or {}), images

    body, images = asyncio.run(look())
    assert images == [Path(str(body["path"])).read_bytes()]
    assert images[0][:8] == b"\x89PNG\r\n\x1a\n"


def test_every_inline_image_field_exists_on_its_result() -> None:
    import ast
    import dataclasses
    import inspect

    from kinetix import api

    # api imports its result types for the type checker only: run just those imports.
    body = ast.parse(Path(api.__file__).read_text("utf-8")).body
    (checked,) = (node for node in body if isinstance(node, ast.If))
    results: dict[str, object] = {}
    exec(compile(ast.Module(checked.body, []), api.__file__, "exec"), results)  # noqa: S102
    for capability in CAPABILITIES:
        signature = inspect.signature(capability.func, eval_str=True, locals=results)
        returned = signature.return_annotation
        fields = {f.name for f in dataclasses.fields(returned)}
        assert set(capability.images) <= fields, (capability.name, capability.images)
    assert {c.name for c in CAPABILITIES if c.images} == {
        "inspect_frames", "render_frames", "review", "variants", "gather"}  # fmt: skip


def test_a_batch_equals_its_calls_one_by_one_and_survives_a_failure(clip: Path) -> None:
    """V11-08b item 13: N calls in one turn. Known answer: the same replies as the calls
    alone, in order; a failure in the middle is {message, fix} and the next call still runs."""
    by = {c.name: c for c in CAPABILITIES}
    calls = [["probe", {"src": str(clip)}], ["probe", {"src": "nope.mp4"}],
             ["inspect_frames", {"src": str(clip), "frames": "0,30"}], ["nosuch", {}]]  # fmt: skip
    done = call(by["batch"], calls=json.dumps(calls))["done"]
    assert isinstance(done, list) and [d["ok"] for d in done] == [True, False, True, False]
    assert done[0]["result"] == call(by["probe"], src=str(clip))
    assert done[2]["result"] == call(by["inspect_frames"], src=str(clip), frames="0,30")
    assert "no such file" in done[1]["result"]["message"] and done[1]["result"]["fix"]
    assert "probe" in done[3]["result"]["fix"]
    with pytest.raises(KinetixError):
        call(by["batch"], calls=json.dumps([["probe", {}]] * 13))
    with pytest.raises(KinetixError):
        call(by["batch"], calls='{"probe": {}}')
