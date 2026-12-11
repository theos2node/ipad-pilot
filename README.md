# iPad Pilot

A lightweight native macOS companion that exposes a wired physical iPad to an AI through MCP: screenshots, taps, drags, typing, app launch, independent finger gestures, game profiles, persistent notes, and a guarded screen-unlock command.

The AI supplies decisions. Pilot supplies observations and bounded input. It does not run a model, guarantee unattended play, or automatically approve developer/security prompts.

## Implementation

- Small AppKit status window: connection health, missing prerequisites, Stop, Reconnect and Copy MCP URL. An optional LaunchAgent keeps control running independently of the window, with AC keep-awake, verified health checks and bounded recovery. Standalone mode still stops when the app quits.
- Python standard-library HTTP/MCP service bound to loopback. No Electron, SwiftUI UI or Python imaging packages. Optional native on-demand live video uses a private browser viewer.
- Signed WebDriverAgent/XCTest runner for screenshots, interface metadata and app management.
- Native CoreDevice touch helper for up to five independently timed contacts on the tested macOS/iPadOS 27 setup.
- Optional dedicated Cloudflare Tunnel for remote MCP access. Every installation has its own capability URL.

## Tested setup

An Apple Silicon Mac running macOS 27.2.1 and Xcode 27.1 beta, with an M1 iPad Pro 11-inch (3rd generation), iPadOS 27.0, paired over USB with Developer Mode enabled. Earlier work also exercised native touch against an M5 iPad Pro. See [findings](docs/findings.md) for exactly what was and was not verified.

The complete app bundle measured approximately 6 MB; its status executable decreased from about 800 KB to 120 KB. Xcode and Apple's device-support packages are separate, much larger prerequisites. These are artifact sizes, not claims about total memory or runtime resource usage.

## Build

1. Install and initialize full Xcode, accept its agreement yourself, and install its device-support components. Command Line Tools alone are insufficient.
2. Pair the wired iPad, enable Developer Mode and authorize UI automation when iPadOS asks.
3. Install `libimobiledevice`, `libusbmuxd`, and, for remote access, `cloudflared` through your package manager.
4. Build and sign your own physical-device [WebDriverAgent](https://github.com/appium/WebDriverAgent) runner with an appropriate provisioning profile.
5. Point `PILOT_WDA_PRODUCTS` at its Products directory containing the physical-device `.xctestrun`, `Debug-iphoneos/WebDriverAgentRunner-Runner.app`, and required frameworks:

```sh
export DEVELOPER_DIR=/Applications/Xcode-27.1.0-Beta.app/Contents/Developer
PILOT_WDA_PRODUCTS=/absolute/path/to/WDA/Build/Products ./build.sh "$PWD/dist"
python3 -m unittest discover -s tests -v
```

This repository does not include a pre-signed runner, provisioning profiles, Apple binaries, tunnel credentials or a ready-to-use public endpoint. The native helper uses private CoreDevice interfaces; Apple may change them. The source currently defaults to the tested Xcode bundle path; adjust `DEVELOPER_DIR` in `native/Main.swift` for your installation.

## Connect

Launch `dist/iPad Pilot.app`. Configuration and private runtime data live under `~/Library/Application Support/iPad Pilot/`. Configure your own named Cloudflare Tunnel and `public_url`; see [deployment](docs/deployment.md). Use Copy MCP URL to connect your AI host to the exact Mac that physically has the iPad.

For a dedicated host, install the background service with `python3 service.py install --app "$HOME/Applications/iPad Pilot.app"`. Quit the standalone app first. See [the dedicated-device workflow](docs/dedicated-device.md) for settings, service controls and recovery behavior.

The default port is `127.0.0.1:8769`. The full `/mcp/<random-capability>` path is a credential. A separate per-launch token protects local administration. The HTTP root does not expose device control. Never publish either token.

## Tools

| Area | Tools |
| --- | --- |
| Observe | `ipad_status`, `ipad_screenshot`, `ipad_wait`, `ipad_list_apps` |
| Input | `ipad_tap`, `ipad_drag`, `ipad_gesture`, `ipad_type`, `ipad_press_button` |
| Apps | `ipad_launch_app` |
| Profiles and memory | `ipad_profiles`, `ipad_select_profile`, `ipad_get_profile`, `ipad_save_profile`, `ipad_update_notes` |
| Session | `ipad_unlock`, `ipad_stop` |
| Live view | `ipad_stream_status`, `ipad_stream_start`, `ipad_stream_stop` |

Touch coordinates refer to the returned screenshot. Each input consumes its `observation_id`; changed app, orientation, profile, session or age invalidates it. Input returns a new screenshot. An uncertain input is never automatically replayed. Every finger releases within the bounded gesture.

[Profiles and memory](docs/profiles.md) describe text menu maps and future recipes. [Unlock and session lifetime](docs/unlock-and-lifetime.md) distinguishes ordinary screen unlock from Xcode's separate authorization.

## Live video

[Private on-demand viewing](docs/live-video.md) adds hardware H.264 capture and browser HLS playback over the existing HTTPS connection. Video starts only while a viewer watches, and stops when the last viewer pauses, closes or loses its lease. There is no saved recording history. The video helper needs macOS Camera permission for the configured USB screen source.

## Provenance

CoreDevice socket bootstrap is adapted from [ipb](https://github.com/ipbtools/ipb). HID report layout was independently implemented using [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) as a protocol reference. WebDriverAgent is a separately built dependency. See [third-party notices](THIRD_PARTY_NOTICES.txt). No project-wide license is declared for the remaining original source in this initial research publication.
