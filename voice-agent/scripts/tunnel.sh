#!/bin/sh
# https tunnel for the web phone (the microphone needs https). Writes the address to runtime/public_url.txt,
# which /phone/qr.svg reads on every request, so the QR code follows the tunnel without a server restart.
# Usage: scripts/tunnel.sh   (from voice-agent/, server already on :7860; Ctrl+C stops the tunnel)
cd "$(dirname "$0")/.." || exit 1
PORT="${PORT:-7860}"
BIN="$(command -v cloudflared || echo runtime/bin/cloudflared)"
if [ ! -x "$BIN" ]; then
  echo "cloudflared fehlt, lade es nach runtime/bin ..."
  mkdir -p runtime/bin
  case "$(uname -sm)" in
    "Darwin arm64") A=cloudflared-darwin-arm64.tgz ;;
    "Darwin x86_64") A=cloudflared-darwin-amd64.tgz ;;
    *) echo "Bitte cloudflared selbst installieren."; exit 1 ;;
  esac
  curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/$A" | tar xz -C runtime/bin || exit 1
fi
trap 'rm -f runtime/public_url.txt; kill $PID 2>/dev/null' EXIT INT TERM
"$BIN" tunnel --no-autoupdate --url "http://localhost:$PORT" > runtime/tunnel.log 2>&1 &
PID=$!
while kill -0 $PID 2>/dev/null; do
  URL=$(grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" runtime/tunnel.log | head -1)
  [ -n "$URL" ] && break
  sleep 1
done
[ -z "$URL" ] && { echo "Tunnel ist nicht gestartet, siehe runtime/tunnel.log"; exit 1; }
echo "$URL" > runtime/public_url.txt
echo "Web-Telefon: $URL/phone   (QR-Code im Dashboard zeigt jetzt dorthin)"
wait $PID
