#!/bin/bash
# Start the Vehicle Command Center Sensor API
# This script starts the sensor_api.py with all services (WebSocket, MQTT, PostgreSQL)

cd /home/komlan/vehicle-command-center

# Export PATH to include user local bin
export PATH="/home/komlan/.local/bin:$PATH"

# Database configuration
export DB_HOST="localhost"
export DB_PORT="5432"
export DB_NAME="vehicle_sensors"
export DB_USER="komlan"
export DB_PASSWORD="komlan"

# MQTT configuration
export MQTT_HOST="localhost"
export MQTT_PORT="1883"

# Server configuration
export API_HOST="0.0.0.0"
export API_PORT="8080"
export WS_PORT="8765"

echo "Starting Vehicle Command Center..."
echo "  HTTP API:    http://0.0.0.0:8080"
echo "  WebSocket:   ws://0.0.0.0:8765"
echo "  MQTT Broker: localhost:1883"
echo "  Database:    PostgreSQL vehicle_sensors"
echo ""

# Run the sensor API
python3 api/sensor_api.py
