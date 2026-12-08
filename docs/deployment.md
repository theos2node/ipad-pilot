# Deployment and host identity

## Private files

The installed app keeps state in `~/Library/Application Support/iPad Pilot/`:

- `config.json`: capability secret, selected profile/device, public URL.
- `admin.token`: per-launch local administration credential.
- `Profiles/` and `Notes/`: private game context and memory.
- `tunnel.yml`: configuration for your own dedicated tunnel.
- Device/helper logs, transient observations, screenshots and test results.

None of these runtime files belongs in a public repository. This publication includes only bundled profile templates. Provisioning profiles, signed iPad apps, machine identifiers and screenshots are also omitted.

## Tunnel configuration

Example only; substitute your own values. Do not copy a live service's URL or credentials.

```yaml
tunnel: YOUR_TUNNEL_ID
credentials-file: /absolute/private/path/YOUR_TUNNEL_ID.json
ingress:
  - hostname: ipad.example.com
    service: http://127.0.0.1:8769
  - service: http_status:404
```

While Pilot is stopped, set `public_url` to `https://ipad.example.com` in its existing private configuration, preserving its generated secret. Do not replace the whole configuration with a sample or publish it. Relaunch, verify tunnel connectivity and physical-device readiness separately, and copy the complete MCP connection URL from the app.

Connect that URL in your AI host. The current server uses the unguessable path as the credential rather than OAuth. Keep TLS at the tunnel endpoint and the local service on loopback. The application's Stop action disables device calls immediately; local Resume/Reconnect is required to resume. A separate token plus loopback Host validation and absence of browser Origin protects local administration.

## Two Macs

A reachable server is not proof that the iPad is attached to that host. Give connections distinct names and compare the physical device and host configuration. In the recorded migration, the original MacBook connection was stopped and disconnected from ChatGPT; the dedicated second-host connection remained active.

The app does not currently return a host label in every remote status response. Explicit endpoint naming is therefore important. Moving the cable does not move an existing MCP URL to the other computer.

## Runtime lifetime

The GUI owns the backend. Its parent-process watcher and quit cleanup stop the tunnel, WDA runner and USB forwarder. Closing the status window leaves the app running; quitting it stops the service. No LaunchAgent, keep-awake power change or login item is installed by default.

Keep the host awake and connected for availability. A future standalone service could preserve the device helper across status-UI restarts, but that lifecycle split is not implemented here. Retrying failed authentication indefinitely is not a reliable keepalive strategy.
