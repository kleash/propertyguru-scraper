#!/bin/sh
# Start the dashboard in the background and restart it if it ever exits.
# Usage: ./start_dashboard.sh    then open http://localhost:8765 (or this Mac's Tailscale IP)
cd "$(dirname "$0")" && mkdir -p output
pkill -f "dashboard.py" 2>/dev/null
nohup sh -c 'while true; do .venv/bin/python dashboard.py; sleep 3; done' >> output/dashboard.log 2>&1 &
echo "Dashboard starting on http://localhost:8765"
