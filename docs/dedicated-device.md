# Dedicated-device workflow

## Prepare the owner-controlled device

For a dedicated iPad, the owner can remove its passcode in Settings → Face ID & Passcode, and set Display & Brightness → Auto-Lock → Never. Leave the iPad and Mac connected to reliable power, with the data cable attached. Removing a passcode does not itself prevent sleep, and does not guarantee that Apple's separate UI-automation authorization will disappear. This setup does not automate that authorization prompt.

Keep Developer Mode and this Mac's pairing active. After rebooting the iPad, reconnecting, changing trust, or seeing an Apple authorization prompt, an owner action may still be required. No passcode is stored for the dedicated-device workflow. No global macOS sleep, login, privacy or security setting is changed by the installer.

## Install

Build and install the app with your existing signed WDA products first. Quit its standalone GUI before installing the service. Use the Python interpreter with which the service should run:

```sh
/opt/homebrew/bin/python3 service.py install --app "$HOME/Applications/iPad Pilot.app"
open "$HOME/Applications/iPad Pilot.app"
```

The status window is optional. Quitting it leaves the installed service running. Launchd restarts the backend after exit and starts it after login, with a 30-second launch throttle. A logged-in user session is required; FileVault/login after a Mac reboot remains manual. Python, Xcode, libimobiledevice, libusbmuxd and Cloudflare remain external prerequisites.

Runtime resources, the service controller and a private `status.json` live beneath `~/Applications/KagamiBridge/workspace/services/ipad-pilot/`. The LaunchAgent is `~/Library/LaunchAgents/com.theodorepasquier.ipad-pilot.service.plist`. Existing private data remains in `~/Library/Application Support/iPad Pilot/`. Reinstall after rebuilding the app to update the service's resource copy.

The service runs `caffeinate -s -w <backend PID>`, preventing system sleep on AC power while the backend lives. It does not keep the Mac display lit or force the host awake on battery. A closed laptop lid, power loss, logout, OS update or reboot can still interrupt availability.

## Recovery and truthful status

Pilot checks the helper through the existing session roughly every 25–30 seconds, without taking screenshots or sending input. A verification older than 60 seconds is not reported as verified control. A failed check invalidates observations, closes the old helper/USB connection and schedules recovery. Previously requested taps, typing and gestures are never replayed.

Connection failures retry after 5, 15, 30 and 60 seconds. Five consecutive failures pause recovery until Reconnect, or a physical disconnect/reconnect. A recognized XCTest automation-authorization timeout pauses immediately. A recently locked device is checked quietly every 30 seconds without repeatedly starting XCTest. USB presence, helper health, tunnel process state and last verification are separate status fields.

Cloudflare exits get at most five startup attempts before service restart is required. Helper logs retain the current and previous file, at most about 2 MiB each. At most three recent XCTest result bundles are retained during retries and removed at clean shutdown. Local child PID records include exact process start time and command identity, so a restarted backend can clean up its own orphaned helper groups without killing unrelated Xcode sessions.

`control_verified` means a recent helper response, not proof that a specific game action succeeded. Check a fresh screenshot for that. A running tunnel process is also not proof that every remote network path is healthy.

## Stop, restart and remove

The UI/MCP **Stop** action revokes device access and persists the disabled state. Restarting the service does not undo it. Local Reconnect resumes.

```sh
python3 "$HOME/Applications/KagamiBridge/workspace/services/ipad-pilot/service.py" status
python3 "$HOME/Applications/KagamiBridge/workspace/services/ipad-pilot/service.py" stop
python3 "$HOME/Applications/KagamiBridge/workspace/services/ipad-pilot/service.py" start
python3 "$HOME/Applications/KagamiBridge/workspace/services/ipad-pilot/service.py" restart
python3 "$HOME/Applications/KagamiBridge/workspace/services/ipad-pilot/service.py" remove
```

`stop` unloads the LaunchAgent until `start` or the next login. `remove` deletes its LaunchAgent, managed runtime and marker; it retains private profiles, notes and connection credentials. Quit/reopen the UI after removing to return to standalone mode.

## Deployment validation

The dedicated host was switched from GUI ownership to the LaunchAgent. The installed app signature was verified, the GUI displayed current readiness, and quitting it left the same backend running. A controlled backend exit was followed by a launchd restart and a new verified iPad session. The GUI then reattached using the rotated local token and quit again without disturbing the service. Native Home-button and tap commands returned fresh screenshots. The AC-only `PreventSystemSleep` assertion was confirmed through macOS power-management diagnostics.
