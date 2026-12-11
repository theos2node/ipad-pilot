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

Standalone mode ties the backend to the GUI process. The optional `service.py` installer creates a per-user LaunchAgent, copies runtime resources beneath `~/Applications/KagamiBridge/workspace/services/ipad-pilot/`, and makes the GUI an optional status client. The service starts after login and restarts after exit; it is not a pre-login daemon and cannot bypass FileVault login after reboot.

A service marker prevents the GUI from starting a second backend. Its local token is regenerated only by the actual backend owner, after acquiring the singleton lock; the GUI rereads it per request. Profiles, notes, the public capability URL and tunnel credentials remain in the existing private data directory. Stop is persisted across restarts; Reconnect/Resume is explicit.

See [dedicated-device setup](dedicated-device.md) for settings, verification and stop/remove commands.
