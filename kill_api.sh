#!/bin/bash
# Kill all sensor_api processes and free port 8080
pkill -f sensor_api.py
sleep 2
sudo fuser -k 8080/tcp 2>/dev/null
sleep 1
echo "All processes killed"
ps aux | grep sensor_api | grep -v grep
echo "Port 8080 check:"
sudo fuser 8080/tcp 2>/dev/null || echo "Port 8080 is free"
