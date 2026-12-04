#!/bin/sh
# Write the runtime config so the same image works in any environment (no hard-coded localhost).
set -e
cat > /usr/share/nginx/html/env.js <<JS
window.__ENV__ = { API_URL: "${API_URL:-/api}" };
JS
exec nginx -g 'daemon off;'
