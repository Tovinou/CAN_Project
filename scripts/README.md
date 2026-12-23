# Project scripts

Run project shell scripts from this folder, or invoke them by path from the project root.

- `./scripts/start_dashboard.sh` builds the C++ demo and starts or reuses the Sensor API.
- `./scripts/start_vehicle_api.sh` starts the Sensor API using credentials from the ignored project `.env` file.
- `./scripts/kill_api.sh` stops Sensor API processes and checks port 8080.
- `./scripts/setup_db.sh` initializes the PostgreSQL role and sensor database using `.env`.

The scripts resolve project files from the repository root, not from the caller's current directory.
Start with `cp .env.example .env`, replace `CHANGE_ME` with a unique secret, and restrict `.env` permissions. Do not commit `.env` or paste its values into chat.