# I smoke-tested 359 MCP servers with zero credentials. Only 28% passed.

There are thousands of MCP servers now. Directories list them, READMEs describe them, and almost none of them answer the only question that matters when you're trying to get work done: **does the install command actually start a working server?**

So I built a harness that finds out. It installs each server in a throwaway sandbox, speaks MCP over stdio with the official SDK, lists the tools, and makes one harmless read-only call. No credentials, no inherited environment variables, no manual setup. If a server only works after you paste in an API key, it fails this test by design.

I ran it across 359 MCP servers. **99 passed end-to-end (28%). 24 were partial. 236 failed.**

Here's what the failure data looks like, and why it's more useful than a simple pass rate.

## What "pass" means here

The sequence is intentionally boring:

1. **Install** from the declared registry (npm or PyPI) into a fresh temp directory.
2. **Handshake** as a real MCP client over stdio.
3. **List tools** and resources.
4. **Call one harmless tool** whose name looks read-only (`list`, `get`, `read`, `search`, `describe`) and never looks destructive (`delete`, `create`, `send`, `exec`).

A server passes if it boots, completes the handshake, lists its tools, and answers that one call without an error result. Each run gets a 120-second wall clock and a resource-limited process.

This is a smoke test, not a security audit. I don't read the server code. "Pass" means it starts and responds — nothing more.

## Where the failures happen

Of the 236 failures, the stage breakdown was:

- **183 at handshake** — the process started, then the MCP connection closed or never completed.
- **37 at install** — the package didn't install or had no runnable entry point.
- **31 at `list_tools`** — the handshake worked, but tool discovery failed.
- **5 at the call stage** — tools were listed, but the read-only call errored.
- **4 hit the wall-clock timeout.**

The handshake number is the interesting one. "Connection closed" was the single most common error (173 of the failures). In practice, that usually means the server process exited immediately because it expected an environment variable, an API key, or a config file. The harness passes an inert placeholder for credentials, so a server that hard-requires a real key will look dead.

That's not the same thing as "the package is broken." It means: **you cannot `npx` this server and expect it to work without reading the README first.**

Some servers are broken in a more basic way. 37 didn't even install. The most common install-stage errors were npm build failures and PyPI packages with no console script or module entry point. Those are the ones I'd call genuinely broken, regardless of credentials.

## Popularity does not predict whether it starts

I sorted the tested servers by GitHub stars and looked at the top 50. Only 14 of those 50 passed (28%) — the same rate as the whole index.

A few examples from the run:

- `@upstash/context7-mcp`: **PASS**, 2 tools, ~10s end-to-end.
- `chrome-devtools-mcp`: **PASS**, 33 tools, ~5.5s.
- `worldmonitor` (~90k stars): **FAIL** at handshake, connection closed.
- `@claude-flow/shared` (~81k stars): **FAIL** at install after ~30s.
- `n8n-mcp`: **FAIL** at handshake after ~58s.

A popular repo can still ship a server that needs a specific Node version, a config file, or a credential before it will say hello. A small repo can work on the first try. The only way to know is to run it.

## What this is useful for

If you're choosing an MCP server, the index lets you filter to the ones that boot without configuration, and see the exact stage and latency for the rest. If your server is listed as failing, you can see whether it failed at install, handshake, tool listing, or the call stage — which is usually enough to know where to look.

Every report has a test date and is marked stale after 7 days. The daily run re-tests a rotating batch, so old results get refreshed instead of quietly rotting.

## Caveats, because they matter

- **Credential-dependent servers fail by design.** An inert placeholder is not a real API key. If your server needs one, a fail here says nothing about whether it works with valid credentials.
- **Tool-call selection is heuristic.** A read-only-looking name can still trigger an external API call, and a destructive-sounding name might be safe. Inputs are inert, but the heuristic is not perfect.
- **This is not a security review.** The sandbox limits CPU, memory, file writes, and process count. It is not a security boundary. A malicious package can still make outbound network calls.
- **A pass is not an endorsement.** It means the server started and answered one call on the test date.

## The index

You can browse the results, filter by status or source, and see the exact error for every server:

**https://vedanshio.github.io/mcp-health/**

If you maintain an MCP server, you can submit it for testing. If you want to see how your server behaves with zero configuration, that's exactly what the index measures.

Methodology, including the resource limits and the call-selection rules: **https://vedanshio.github.io/mcp-health/methodology.html**

If you've been burned by an MCP server that looked fine in the README and died on `npx`, I'd like to hear which one — and whether the failure was credentials or something more interesting.
