#!/bin/zsh
set -euo pipefail
TASK_ROOT="${0:A:h}"
PILOT_OUTPUT="${1:-$TASK_ROOT/dist}"
PILOT_APP="$PILOT_OUTPUT/iPad Pilot.app"
PILOT_WDA="${PILOT_WDA_PRODUCTS:-$TASK_ROOT/WDA}"
mkdir -p "$PILOT_APP/Contents/MacOS" "$PILOT_APP/Contents/Resources/profiles"
if [[ ! -x "$PILOT_APP/Contents/MacOS/iPadPilot" || "$TASK_ROOT/native/Main.swift" -nt "$PILOT_APP/Contents/MacOS/iPadPilot" ]]; then
  swiftc -parse-as-library -O -framework AppKit -framework Security -target arm64-apple-macosx14.0 "$TASK_ROOT/native/Main.swift" -o "$PILOT_APP/Contents/MacOS/iPadPilot"
fi
cp "$TASK_ROOT/live_video.py" "$PILOT_APP/Contents/Resources/live_video.py"
ditto "$TASK_ROOT/web" "$PILOT_APP/Contents/Resources/web"
cp "$TASK_ROOT/backend.py" "$PILOT_APP/Contents/Resources/backend.py"
cp "$TASK_ROOT/touch-test.html" "$PILOT_APP/Contents/Resources/touch-test.html"
if [[ ! -x "$PILOT_APP/Contents/Resources/touch-transport" || "$TASK_ROOT/native/TouchTransport.m" -nt "$PILOT_APP/Contents/Resources/touch-transport" ]]; then
  xcrun clang -O2 -fno-objc-arc -fblocks -F/Library/Developer/PrivateFrameworks \
    -F/Library/Developer/PrivateFrameworks/CoreDevice.framework/Frameworks \
    -F/Library/Apple/System/Library/PrivateFrameworks \
    -F"$(xcode-select -p)/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk/System/Library/PrivateFrameworks" \
    -framework Foundation -framework CoreFoundation -framework CoreDevice -framework CoreDeviceUtilities -framework RemoteXPC \
    "$TASK_ROOT/native/TouchTransport.m" -o "$PILOT_APP/Contents/Resources/touch-transport"
  codesign --force --sign - "$PILOT_APP/Contents/Resources/touch-transport"
fi
PILOT_VIDEO="$PILOT_APP/Contents/Resources/Pilot Video.app"
mkdir -p "$PILOT_VIDEO/Contents/MacOS"
if [[ ! -x "$PILOT_VIDEO/Contents/MacOS/PilotVideo" || "$TASK_ROOT/native/VideoStream.swift" -nt "$PILOT_VIDEO/Contents/MacOS/PilotVideo" ]]; then
  swiftc -O -framework AppKit -framework AVFoundation -framework CoreMediaIO -framework VideoToolbox "$TASK_ROOT/native/VideoStream.swift" -o "$PILOT_VIDEO/Contents/MacOS/PilotVideo"
fi
cp "$TASK_ROOT/native/VideoStream-Info.plist" "$PILOT_VIDEO/Contents/Info.plist"
codesign --force --sign - "$PILOT_VIDEO"
if [[ -f "$TASK_ROOT/THIRD_PARTY_NOTICES.txt" ]]; then
  cp "$TASK_ROOT/THIRD_PARTY_NOTICES.txt" "$PILOT_APP/Contents/Resources/THIRD_PARTY_NOTICES.txt"
fi
cp "$TASK_ROOT"/profiles/*.json "$PILOT_APP/Contents/Resources/profiles/"
if [[ ! -d "$PILOT_APP/Contents/Resources/WDA" ]]; then
  ditto "$PILOT_WDA" "$PILOT_APP/Contents/Resources/WDA"
fi
cat > "$PILOT_APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>iPad Pilot</string>
<key>CFBundleDisplayName</key><string>iPad Pilot</string>
<key>CFBundleExecutable</key><string>iPadPilot</string>
<key>CFBundleIdentifier</key><string>com.theodorepasquier.ipad-pilot</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.3.0</string>
<key>CFBundleVersion</key><string>4</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
<key>NSLocalNetworkUsageDescription</key><string>Connect to the iPad control service running on this Mac.</string>
</dict></plist>
PLIST
# Preserve the existing developer signatures of the nested iPad helper.
codesign --force --sign - "$PILOT_APP"
echo "Built $PILOT_APP"
