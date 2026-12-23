# Raspberry Pi Zero 2 W Edge Deployment Guide

This guide walks you through deploying the Vehicle Command Center on a **Raspberry Pi Zero 2 W** (512MB RAM, quad-core 1GHz ARM Cortex-A53).

## Hardware Requirements

- Raspberry Pi Zero 2 W board
- MicroSD card (16GB minimum, Class 10 recommended)
- USB-C power supply (5V/2.5A)
- USB-to-serial adapter (for initial setup, optional)
- Ethernet adapter or Wi-Fi connection

## Software Stack

| Component | Version | RAM Usage | Purpose |
|-----------|---------|-----------|---------|
| Raspberry Pi OS | Bookworm (64-bit) | ~100MB | Base OS |
| Python 3.11+ | System | ~30MB | Sensor API runtime |
| Mosquitto | 2.0+ | ~10MB | MQTT broker |
| PostgreSQL 16 | 16.x | ~80MB | Database server |
| TimescaleDB | 2.14+ | ~20MB | Time-series extension |
| Sensor API | Custom | ~50MB | WebSocket + MQTT + DB |

**Total estimated RAM: ~290MB** (well within 400MB target)

---

## Step 1: Install Raspberry Pi OS

1. Download **Raspberry Pi Imager** from https://www.raspberrypi.com/software/
2. Select **Raspberry Pi Zero 2 W** and **Raspberry Pi OS (64-bit)**
3. Click the gear icon to enable:
   - **SSH**: Enable with password or public key
   - **Wi-Fi**: Set SSID and password
   - **Localization**: Set locale, timezone, keyboard
4. Write to microSD card and insert into Pi
5. Power on and SSH in:
   ```bash
   ssh pi@raspberrypi.local
   # Set a unique password during the initial OS setup; never keep default credentials.
   ```

## Step 2: System Preparation

```bash
# Update system
sudo apt update && sudo apt full-upgrade -y
sudo reboot

# Increase swap for compilation (revert after)
sudo sed -i 's/^CONF_SWAPSIZE=.*/CONF_SWAPSIZE=1024/' /etc/dphys-swapfile
sudo systemctl restart dphys-swapfile

# Disable unused services to free RAM
sudo systemctl disable bluetooth
sudo systemctl disable raspberrypi-net-mods
sudo systemctl disable triggerhappy

# Install build dependencies
sudo apt install -y python3-pip python3-venv git build-essential \
    libpq-dev libssl-dev pkg-config
```

## Step 3: Install Mosquitto MQTT Broker

```bash
sudo apt install -y mosquitto mosquitto-clients

# Configure for minimal resource usage
sudo tee /etc/mosquitto/conf.d/vehicle.conf << 'EOF'
listener 1883
allow_anonymous true
persistence false
log_type error
log_type warning
EOF

# Start and enable
sudo systemctl enable mosquitto
sudo systemctl start mosquitto

# Verify
mosquitto_sub -t "test" -d &
mosquitto_pub -t "test" -m "hello"
# You should see the message echoed
```

## Step 4: Install PostgreSQL + TimescaleDB

```bash
# Add PostgreSQL repository
sudo apt install -y gnupg2 wget lsb-release
sudo sh -c 'echo "deb http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list'
wget --quiet -O - https://www.postgresql.org/media/keys/ACCC4CF8.asc | sudo apt-key add -
sudo apt update

# Install PostgreSQL 16
sudo apt install -y postgresql-16

# Install TimescaleDB
sudo apt install -y timescaledb-2-timescaledb-postgresql-16

# Enable TimescaleDB extension
sudo tee -a /etc/postgresql/16/main/conf.d/timescaledb.conf << 'EOF'
shared_preload_libraries = 'timescaledb'
EOF

# Optimize PostgreSQL for Pi Zero 2 W (512MB RAM)
sudo tee /etc/postgresql/16/main/conf.d/pi-optimization.conf << 'EOF'
# Memory settings for 512MB RAM
shared_buffers = 32MB
effective_cache_size = 96MB
work_mem = 1MB
maintenance_work_mem = 16MB
max_connections = 10

# Minimal WAL for single-node
wal_level = minimal
max_wal_senders = 0

# Logging
logging_collector = on
log_directory = 'log'
EOF

# Start PostgreSQL. The application role/database are configured after deployment.
sudo systemctl enable --now postgresql
```

## Step 5: Deploy the Sensor API

```bash
# Install the project at the path used by vehicle-sensor-api.service.
sudo apt install -y rsync
sudo useradd --system --no-create-home --shell /usr/sbin/nologin vehicle-api
sudo install -d -o root -g vehicle-api -m 0750 /opt/vehicle-command-center
# Sync code, but never copy the workstation's .env or generated build artifacts.
sudo rsync -a --exclude='.env' --exclude='.venv/' --exclude='/build/' \
  --exclude='/CANProject' /path/to/vehicle-command-center/ /opt/vehicle-command-center/
sudo chown -R root:vehicle-api /opt/vehicle-command-center
sudo chmod -R g+rX /opt/vehicle-command-center
cd /opt/vehicle-command-center

# Create a virtual environment
sudo python3 -m venv .venv

# Install Python dependencies
sudo .venv/bin/python3 -m pip install --upgrade pip
sudo .venv/bin/python3 -m pip install -r requirements.txt

# Create the ignored project environment file; replace CHANGE_ME with a unique password.
sudo test -e .env || sudo cp .env.example .env
sudo chown root:vehicle-api .env
sudo chmod 640 .env
sudoedit .env
sudo ./scripts/setup_db.sh
```

## Step 6: Create Systemd Service

```bash
# Install both tracked service units. They read the ignored project .env directly.
sudo install -o root -g root -m 0644 vehicle-sensor-api.service /etc/systemd/system/
sudo install -o root -g root -m 0644 vehicle-opcua-server.service /etc/systemd/system/

sudo systemctl daemon-reload
sudo systemctl enable --now vehicle-sensor-api vehicle-opcua-server

# Check status
sudo systemctl status vehicle-sensor-api vehicle-opcua-server
journalctl -u vehicle-sensor-api -u vehicle-opcua-server -f
curl http://127.0.0.1:8080/api/health
curl http://127.0.0.1:8080/api/opcua/status
ss -ltn | grep ':4840'
```

## Step 7: Access the Dashboard

The dashboard is served by the Python HTTP server on port 8080:

```
http://<pi-ip-address>:8080
```

The WebSocket endpoint is:
```
ws://<pi-ip-address>:8765
```

The OPC UA endpoint is `opc.tcp://<pi-ip-address>:4840`. Verify it with an OPC UA client such as UaExpert by connecting to that endpoint and browsing `Objects/VehicleSensors`; the vehicle sensor nodes are read-only. The server currently uses no configured authentication or encryption, so allow port `4840` only from trusted LAN clients.

### Modbus RTU hardware check

RTU cannot be validated by the software-only build or by checking whether a serial port exists. Connect a USB/RS-485 adapter to a powered Modbus RTU slave, confirm the adapter path and serial settings, then run the C++ client with a user that can access the device:

```bash
ls -l /dev/serial/by-id/
./CANProject --modbus-rtu /dev/ttyUSB0 9600 1
```

Replace the device path, baud rate, and slave ID with the values for the attached equipment. On Raspberry Pi, serial access commonly requires membership in the `dialout` group; re-login after changing group membership. A successful read of the slave's input registers is the hardware verification; CRC/unit tests alone are not.

### Optional: Nginx Reverse Proxy

```bash
sudo apt install -y nginx

sudo tee /etc/nginx/sites-available/vehicle << 'EOF'
server {
    listen 80;
    server_name _;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location /ws {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
    }
}
EOF

sudo ln -s /etc/nginx/sites-available/vehicle /etc/nginx/sites-enabled/
sudo systemctl restart nginx
```

## Step 8: Memory Optimization Tips

### Reduce RAM Usage

```bash
# Reduce systemd journal size
sudo tee /etc/systemd/journald.conf.d/size.conf << 'EOF'
[Journal]
SystemMaxUse=50M
MaxRetentionSec=1day
EOF

# Disable desktop environment (headless)
sudo raspi-config
# Choose "System Options" -> "Desktop / CLI" -> "Console Autologin"

# Use lightweight alternatives
sudo apt remove -y rpi-eeprom-update raspi-config  # If not needed
```

### Monitor Resource Usage

```bash
# Check RAM usage
free -h

# Check process memory
ps aux --sort=-%mem | head -10

# Check service status
sudo systemctl status vehicle-sensor-api mosquitto postgresql

# Monitor in real-time
watch -n 1 'free -h; echo; ps aux --sort=-%mem | head -5'
```

## Step 9: Testing MQTT Integration

```bash
# Subscribe to all sensor topics
mosquitto_sub -t "vehicle/#" -v

# Send a command to set headlights
mosquitto_pub -t "vehicle/commands/set_headlights" -m '{"param": "low"}'

# Send a command to set target temperature
mosquitto_pub -t "vehicle/commands/set_target_temp" -m '{"param": "22"}'

# Toggle hazard lights
mosquitto_pub -t "vehicle/commands/toggle_hazard" -m '{}'
```

## Step 10: Database Queries

```bash
# Connect to the database
sudo -u postgres psql -d vehicle_sensors

# Query recent speed readings
SELECT time, value, unit FROM sensor_readings
WHERE sensor_id = 'speed'
ORDER BY time DESC LIMIT 10;

# Query average RPM over last hour
SELECT avg(value) as avg_rpm
FROM sensor_readings
WHERE sensor_id = 'rpm'
AND time > now() - interval '1 hour';

# TimescaleDB continuous aggregate (for fast historical queries)
CREATE MATERIALIZED VIEW sensor_avg_1min
WITH (timescaledb.continuous) AS
SELECT time_bucket('1 minute', time) AS bucket,
       sensor_id, avg(value) AS avg_value,
       min(value) AS min_value, max(value) AS max_value
FROM sensor_readings
GROUP BY bucket, sensor_id;
```

## Troubleshooting

### API won't start
```bash
# Check logs
journalctl -u vehicle-sensor-api -n 50

# Check if port 8080 is in use
sudo lsof -i :8080

# Check Python dependencies
source /opt/vehicle-command-center/.venv/bin/activate
pip list | grep -E "websockets|paho|psycopg2"
```

### MQTT not connecting
```bash
# Check Mosquitto status
sudo systemctl status mosquitto

# Test local connection
mosquitto_pub -t "test" -m "hello"
mosquitto_sub -t "test" -C 1
```

### Database not connecting
```bash
# Check PostgreSQL status
sudo systemctl status postgresql

# Test connection
sudo -u postgres psql -c "SELECT 1;"

# Check TimescaleDB extension
sudo -u postgres psql -d vehicle_sensors -c "SELECT * FROM timescaledb_information.versions;"
```

### Out of memory
```bash
# Check OOM killer logs
dmesg | grep -i "out of memory"

# Reduce PostgreSQL memory
sudo nano /etc/postgresql/16/main/conf.d/pi-optimization.conf
# Lower shared_buffers to 16MB if needed
sudo systemctl restart postgresql
```

## Backup and Recovery

```bash
# Backup database
sudo -u postgres pg_dump vehicle_sensors > backup_$(date +%Y%m%d).sql

# Restore database
sudo -u postgres psql -d vehicle_sensors < backup_20240101.sql

# Backup entire project
tar czf artifacts_backup.tar.gz ~/artifacts
```

## Performance Notes

- The Pi Zero 2 W can handle ~1Hz sensor updates with all services running
- WebSocket latency is typically <200ms on local network
- TimescaleDB writes are batched (100 rows per insert) for efficiency
- For production use, consider a Pi 3/4/5 for headroom
