# Security

KinetixHTML runs on your machine. It opens servers on `127.0.0.1` and runs edit code
(`edit.html`) in your own Chrome. This page says what it defends and what it does not, and how
to report a hole.

## Reporting
Please report it privately through GitHub's "Report a vulnerability" (Security tab), not in a
public issue. Include the command or request that shows it. We reply within a week.

## What it defends (ADR-111, tested in `tests/test_locked_door.py`)
- **Loopback is a public address.** Any web page you visit can send requests to `127.0.0.1`.
  Every server (Studio, Home, preview, export, MCP HTTP) has one gate:
  - a Host allowlist, which stops DNS rebinding;
  - a 128-bit per-server token (`?kx=` once, then a SameSite=Strict HttpOnly cookie, or the
    `Authorization: Bearer` header for MCP HTTP);
  - writes need the token said, with no foreign Origin;
  - bounded bodies, sockets, threads and timeouts.
- **An edit is untrusted code.** It plays on its own origin, sandboxed, with a hash CSP. It can
  read only the files it declares, and media outside its folder only when it names them.
- **Your footage is read-only.** Nothing is written into source folders (ADR-094).

## What it does not defend
- A hostile `edit.html` can play the media files it names, and it has no `connect-src` CSP yet.
  Do not open edits from strangers. (ADR-111 says when that changes.)
- It is not built to be served beyond loopback: there is no TLS and no sign-in.

## Data that leaves the machine
Nothing leaves by default. Two features send data when you turn them on:
- **`GEMINI_API_KEY` set:** song lyrics are heard by Google's Gemini API (ADR-112). The song's
  audio (16 kHz mono) goes to `generativelanguage.googleapis.com` with `store: false`.
  The key is read from the environment only. It is sent in a header, never in a URL, and never
  written to the cache, a log or the repo. Unset the key to keep audio local.
- **`fetch`** asks the stock providers you name with your query (`resources.md`).

## Secrets
- Never commit keys. `tools/` (local binaries such as gemini-api-cli) is gitignored.
- Server tokens live in `.kinetix-cache/` (gitignored), and are new for every server start.
