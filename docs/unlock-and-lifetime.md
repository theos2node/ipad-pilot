# Unlock, authentication and session lifetime

## Ordinary lock screen

A running authorized helper remained connected while the tested M1 iPad's screen slept. Screenshots returned black while asleep. A remote Home-button event woke the display; a swipe exposed Face ID and then the passcode keypad. A short sequence of native touch contacts successfully entered the owner-provided code and reached the Home screen. No passcode was saved in profiles or notes.

`ipad_unlock(passcode="<four-digit-code>")` now packages that flow into a single MCP call. The passcode is request-only, not saved or echoed by Pilot; the AI host may retain tool arguments. An already unlocked device returns without typing. The routine requires:

1. A live, authorized helper and native CoreDevice input.
2. A positively identified system lock-screen keypad.
3. An empty passcode field matching the supplied length and all ten identifiable keys.
4. One native submission, followed by a real device lock-state check.

An uncertain or unsuccessful submission blocks another attempt until local Reconnect. There are no guessed codes, automatic retries or stored credential fallback. The current implementation supports four numeric digits. Other keypad layouts are unverified.

The guarded keypad-coordinate mapping succeeded on the live device during development. The newly packaged endpoint was discovered over public MCP and passed automated tests, but its final full lock/unlock live test was interrupted by renewed Xcode authorization. Do not conflate the earlier successful procedure with complete end-to-end verification of the new endpoint.

## Xcode/UI-automation authorization is different

Starting a fresh XCTest/WebDriverAgent session can require the owner to authorize UI automation by entering the device passcode, even when the device is already unlocked. In the recorded run, XCTest emitted `Timed out while enabling automation mode` after approximately 60 seconds. Pilot's own outer startup deadline is 120 seconds; these are different timeouts.

Apple's Developer Tools engineer explains that the additional approval can recur roughly daily and has no officially supported automated passcode-entry method: [Apple Developer Forums, thread 693273](https://developer.apple.com/forums/thread/693273). This statement concerns authorization before UI testing starts, not every possible independent input path. Pilot does not automatically approve it. A helper-dependent unlock command cannot recover a helper that is itself waiting for authorization.

## Keeping the current setup available

- Keep the host Mac awake, Pilot running, and USB connected.
- In standalone mode, closing the status window leaves the process alive; quitting stops its helpers. In managed mode the optional UI can quit while the background service continues.
- The tested iPad screen sleep did not end its existing authorized session.
- Avoid unnecessary Stop/Reconnect cycles: they stop and recreate the helper.
- Neither keeping the screen awake nor sending heartbeats guarantees renewal of Apple's authorization.
- Reboots, crashes, disconnects and expired authorization can require owner action. The optional login service is installed explicitly; no periodic passcode-entry job is installed.

## Unofficial recovery research

[ipb](https://github.com/ipbtools/ipb) documents independent CoreDevice HID and screen-capture/stream paths without XCTest. Pilot already uses a related native touch mechanism. An independent observation-plus-input path could be investigated for recovery when WDA is unavailable. Whether it accepts input on the specific Xcode authorization prompt is unverified here. No bypass or automatic trust-prompt approval is implemented.

A hardware keyboard/mouse bridge is a separate possible control channel, also untested for this prompt. Removing the device passcode was discussed as a tradeoff, but was not performed.

## Dedicated operation

The optional background service, AC keep-awake assertion, persisted Stop, periodic health verification and bounded retries are now implemented. See [dedicated-device workflow](dedicated-device.md). These measures do not bypass Apple authentication or guarantee an immortal XCTest session.
