#!/bin/sh
set -eu
cd "$(dirname "$0")"
bundle="build/Immich Album Sync.app"
mkdir -p "$bundle/Contents/MacOS"
cp Info.plist "$bundle/Contents/"
xcrun swiftc -swift-version 5 -O PhotosBridge.swift -o "$bundle/Contents/MacOS/photos-bridge" \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist
codesign --force --sign - "$bundle"
"$bundle/Contents/MacOS/photos-bridge" version
