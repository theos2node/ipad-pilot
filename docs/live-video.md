# Private on-demand live video

Pilot 1.3 adds a browser viewer over the existing HTTPS endpoint. The remote link is a separate view-only capability, formatted `/watch#<private-view-key>`. It does not grant MCP input or local administration. The fragment is exchanged for a Secure, HttpOnly, SameSite=Strict viewer cookie and removed from the address bar. No third-party scripts or analytics are loaded. Keep the original private link for reopening the viewer.

The page starts watching when visible, supports Pause/Watch live, and pauses when hidden. Pausing or closing releases its lease. If a browser disappears without a clean close, its lease expires after 20 seconds. One viewer leaving does not stop another active viewer. Viewing sessions expire after eight hours; reopen the original link when needed. Merely loading the public HTML, requesting stream status, or calling `ipad_stream_start` does not start capture.

## Capture and playback

A small Swift helper app uses the USB CoreMediaIO/AVFoundation screen source and hardware H.264 encoding through AVAssetWriter. The target is 15 fps, 1.8 Mbps, with the long edge capped at 1280 pixels and the iPad aspect ratio preserved. Actual bitrate depends on the picture. No microphone or audio output is attached. Camera permission is required because macOS exposes the USB screen as a capture device. Grant it to iPad Pilot Video on the host when prompted. The source is pinned to the configured capture ID and the selected physical iPad must be present over USB; there is no webcam fallback.

The helper connects to a private local Unix socket. The service holds at most eight H.264 fragments plus initialization data in RAM, with each packet capped at 4 MiB. It generates an HLS playlist and serves authenticated, current-generation fragments. Old fragments, stopped-session buffers and stale generations are discarded. No recording files or video history are created. A native helper exits when its live marker disappears or its owning backend dies. Startup recovery is bounded; a fresh user resume can retry after a permission or connection failure.

The browser uses a pinned local hls.js light build when Media Source Extensions are available, with native HLS as a fallback. This is a few-seconds-delay view, rather than a sub-second WebRTC session. It works over the existing HTTPS tunnel without a media server, UDP/TURN configuration, VPN client, FFmpeg or Docker. Video capture and viewing do not take MCP screenshots or consume/invalidate its observation IDs.

## Configuration and controls

Private runtime configuration adds `watch_secret` and `stream_capture_id`. The latter is the AVFoundation muxed device's exact capture ID; it is not necessarily its USB UDID. Bind it only after checking the wired iPad fingerprint and the available USB screen sources. A cable/device change may require rebinding. Never publish either runtime configuration or a private watch URL.

MCP exposes `ipad_stream_status`, `ipad_stream_start` (returns the private link), and `ipad_stream_stop` (stops capture and revokes current viewer sessions). `ipad_status` also reports stream state. Existing clients may need to refresh tool discovery for the three new tools. Local admin status includes `watch_url`; local admin `rotate_watch_key` revokes the old link and current viewers without changing the MCP credential. Pilot's global Stop disables both viewing and input.

## Verification

The deployed M1 iPad produced 1280 × 894 H.264 video while the public MCP connection remained usable. A remote Chromium browser decoded advancing frames. MCP screenshots, a Home-button command and a native tap succeeded during playback; both screen changes appeared in the live video. Pause returned the service to zero viewers, zero video buffer bytes and no native capture process; resume restarted playback, and closing the browser stopped it again. An abandoned-viewer test stopped capture after about 22 seconds and returned the RAM buffer to zero. Automated tests cover separate credentials, cookie attributes, inert public HTML, origin checks, bounded memory, expired/stale media, multiple viewers, bounded startup retries, global Stop and view-key revocation.

Hardware performance is content-dependent. During one static-settings capture the native helper used about 47 MiB RSS and 11% of one CPU core; this excludes the browser, Python, Cloudflare and Apple's existing automation processes and is not a gameplay benchmark. Idle viewing adds no capture/encoder process.
