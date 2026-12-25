#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOGO_SRC="$ROOT_DIR/../static/move-logo-3d.png"
SDK_DIR="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
BUILD_TOOLS="$SDK_DIR/build-tools/35.0.0"
PLATFORM_JAR="$SDK_DIR/platforms/android-35/android.jar"
JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home}"
export PATH="$JAVA_HOME/bin:$BUILD_TOOLS:$PATH"

BUILD_DIR="$ROOT_DIR/build"
DIST_DIR="$ROOT_DIR/dist"
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/compiled_res" "$BUILD_DIR/gen" "$BUILD_DIR/classes" "$BUILD_DIR/dex" "$DIST_DIR"

# 1. Generate Android mipmap icons + splash drawable from 3D Move logo
mkdir -p "$ROOT_DIR/res/drawable" \
         "$ROOT_DIR/res/mipmap-mdpi" \
         "$ROOT_DIR/res/mipmap-hdpi" \
         "$ROOT_DIR/res/mipmap-xhdpi" \
         "$ROOT_DIR/res/mipmap-xxhdpi" \
         "$ROOT_DIR/res/mipmap-xxxhdpi"

sips -Z 384 "$LOGO_SRC" --out "$ROOT_DIR/res/drawable/move_logo_3d.png" >/dev/null
sips -Z 48  "$LOGO_SRC" --out "$ROOT_DIR/res/mipmap-mdpi/ic_launcher.png" >/dev/null
sips -Z 72  "$LOGO_SRC" --out "$ROOT_DIR/res/mipmap-hdpi/ic_launcher.png" >/dev/null
sips -Z 96  "$LOGO_SRC" --out "$ROOT_DIR/res/mipmap-xhdpi/ic_launcher.png" >/dev/null
sips -Z 144 "$LOGO_SRC" --out "$ROOT_DIR/res/mipmap-xxhdpi/ic_launcher.png" >/dev/null
sips -Z 192 "$LOGO_SRC" --out "$ROOT_DIR/res/mipmap-xxxhdpi/ic_launcher.png" >/dev/null

# 2. Compile & link Android resources
aapt2 compile --dir "$ROOT_DIR/res" -o "$BUILD_DIR/compiled_res/res.zip"
aapt2 link \
  -o "$BUILD_DIR/move-unsigned.apk" \
  -I "$PLATFORM_JAR" \
  --manifest "$ROOT_DIR/AndroidManifest.xml" \
  --java "$BUILD_DIR/gen" \
  -R "$BUILD_DIR/compiled_res/res.zip" \
  --auto-add-overlay

# 3. Compile Java sources
javac --release 11 \
  -classpath "$PLATFORM_JAR" \
  -d "$BUILD_DIR/classes" \
  "$BUILD_DIR/gen/com/move/app/R.java" \
  "$ROOT_DIR/src/com/move/app/SensorEngine.java" \
  "$ROOT_DIR/src/com/move/app/WatchDialView.java" \
  "$ROOT_DIR/src/com/move/app/SarvamApiClient.java" \
  "$ROOT_DIR/src/com/move/app/MainActivity.java"

# 4. Dex compiled bytecode
d8 --min-api 26 --lib "$PLATFORM_JAR" --output "$BUILD_DIR/dex" $(find "$BUILD_DIR/classes" -name "*.class")

# 5. Add classes.dex into APK
(cd "$BUILD_DIR/dex" && zip -q "$BUILD_DIR/move-unsigned.apk" classes.dex)

# 6. Align APK
zipalign -f -p 4 "$BUILD_DIR/move-unsigned.apk" "$BUILD_DIR/move-aligned.apk"

# 7. Sign APK with debug keystore
KEYSTORE="$HOME/.android/debug.keystore"
if [ ! -f "$KEYSTORE" ]; then
  mkdir -p "$HOME/.android"
  keytool -genkey -v -keystore "$KEYSTORE" -storepass android -alias androiddebugkey \
    -keypass android -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US"
fi

apksigner sign \
  --ks "$KEYSTORE" \
  --ks-key-alias androiddebugkey \
  --ks-pass pass:android \
  --key-pass pass:android \
  --out "$DIST_DIR/move-debug.apk" \
  "$BUILD_DIR/move-aligned.apk"

apksigner verify "$DIST_DIR/move-debug.apk"
echo "BUILT_APK=$DIST_DIR/move-debug.apk"
