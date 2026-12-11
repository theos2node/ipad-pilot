# Findings and verification record

Recorded December 8, 2026. These are observations from a particular beta OS/toolchain setup, not promises for all Apple devices.

## Confirmed

| Finding | Evidence / practical consequence |
| --- | --- |
| M1 iPad control over USB | Physical M1 iPad Pro 11-inch (3rd generation), iPadOS 27.0; wired, paired, Developer Mode enabled. Fresh screenshots and Home input verified. Honkai: Star Rail was foregrounded and captured. |
| M5 touch work | Earlier native-helper work exercised an M5 iPad Pro, including multiple independently timed contacts. The original source notes successful validation on that device. This publication did not rerun that entire matrix. |
| Screen sizes | Each screenshot carries exact image dimensions, logical size and orientation. Input scales from screenshot pixels. Existing game-coordinate presets still require layout-specific calibration. |
| Screen sleep | The authorized helper stayed connected; asleep screenshots were black. Home woke the M1 display, exposing the lock screen. |
| Ordinary unlock | Native wake/swipe and a short owner-authorized keypad sequence reached the Home screen. A slower tool-by-tool sequence allowed the display to sleep before completion; one short native sequence succeeded. |
| Authorization expiry | A fresh Xcode helper launch timed out after about 60 seconds while enabling automation mode. The normal device lock-state query did not by itself identify this separate authorization requirement. |
| Missing Xcode initialization | Command Line Tools alone did not supply the required developer runtime. Full Xcode, agreement acceptance and first-launch support installation were necessary on the new host. |
| Wrong endpoint masquerading as USB failure | The original host's reachable MCP reported no iPad while the second host's MCP returned a working HSR screenshot. A separate, clearly named connection resolved the routing ambiguity. |
| Misleading status fixed | USB was detected by libimobiledevice while Xcode's unaccepted agreement blocked metadata discovery. The app previously reported no wired iPad. It now retains independent USB detection and exposes the developer-runtime error. |
| Lightweight status UI | AppKit replaced the SwiftUI preview/editor interface. UI executable approximately 800 KB → 120 KB; complete application bundle approximately 6 MB. No idle screenshot preview. |
| Persistent context | Profile definitions are cached by file metadata; notes live separately and reject stale revision writes. Automated tests verify persistence across reconstruction and definition updates. |
| Protocol | Public HTTPS MCP tool discovery and screenshot calls succeeded against the second host; 17 tools are exposed in this source. |

## Automated verification

22 tests pass in the recorded macOS development environment. They cover input scaling, bounded durations, independent contact release, native orientation transforms, unsupported WDA contact combinations, invalid profile IDs, HTTP capability/local-admin boundaries, Origin and protocol rejection, notifications, stale observations, uncertain-input replay prevention, Stop/key rotation, profile knowledge, notes persistence/conflicts, independent USB status, already-unlocked no-input behavior, unlock retry blocking, and guarded system-keypad geometry.

A CPU-only GitHub workflow runs these tests. It does not build or sign WDA, interact with a physical device, or prove secure-screen behavior.

## Important limits

- The complete new `ipad_unlock` endpoint still needs a successful end-to-end live locked-device run after UI-automation authorization; its constituent native procedure and guarded mapping were live-tested.
- The WDA fallback is restricted to two simultaneous-start contacts. Earlier tests observed incorrect extra contact/identity behavior with more complicated fallback gestures. Native CoreDevice is the path for five independently timed fingers.
- The native helper generates approximately 16 ms-spaced reports plus exact transitions. This is approximate execution timing, not a real-time control guarantee.
- Honkai menu routes and coordinate presets have not been calibrated into an executable daily routine. Game resources were downloading in some screenshots; downloading or opening an app is not proof that a gameplay task completed.
- Bot integrations, automatic Xcode authorization, WDA-independent recovery, background login-service persistence and a stored passcode are not implemented.
- Lower executable size does not prove lower total system memory, idle power or CPU. No rigorous before/after resource benchmark was collected.

## References

- [Apple: Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device/)
- [Apple: USB accessories and locking](https://support.apple.com/en-gb/111806)
- [Apple: UI automation passcode discussion](https://developer.apple.com/forums/thread/693273)
- [WebDriverAgent](https://github.com/appium/WebDriverAgent)
- [Appium device preparation](https://appium.github.io/appium-xcuitest-driver/latest/device-preparation/)
- [ipb CoreDevice research](https://github.com/ipbtools/ipb)
- [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)

## Dedicated host service update

The dedicated-device implementation adds an optional LaunchAgent, AC-only keep-awake assertion, fresh helper verification, bounded recovery, durable Stop and bounded child logs. The automated suite now has 28 passing tests, including a real headless-process restart/token-rotation test. See [setup and limitations](dedicated-device.md). Removing the device passcode and disabling Auto-Lock remain owner-controlled prerequisites; these are separate from developer/UI-automation authorization.
