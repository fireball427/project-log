#!/bin/sh
# Opens the served page in a window of its own, once the server answers.
url=http://127.0.0.1:8765/
for _ in $(seq 60); do
  # Only a connection, because every page request rebuilds.
  python3 -c 'import socket; socket.create_connection(("127.0.0.1", 8765), 1)' 2>/dev/null && break
  sleep 1
done
for browser in brave-browser google-chrome chromium chromium-browser microsoft-edge; do
  if command -v "$browser" >/dev/null; then
    exec "$browser" --app="$url"
  fi
done
exec xdg-open "$url"
