#include "opcua_server.hpp"

#include <chrono>
#include <iostream>
#include <mutex>

namespace {

std::mutex g_print_mutex;

void log(const std::string& msg) {
    std::lock_guard<std::mutex> lock(g_print_mutex);
    std::cout << "[OPC UA] " << msg << '\n';
}

} // namespace

// ---------------------------------------------------------------------------
// Construction / destruction
// ---------------------------------------------------------------------------

OpcUaServer::OpcUaServer(uint16_t port) : port_(port) {}

OpcUaServer::~OpcUaServer() {
    stop();
}

// ---------------------------------------------------------------------------
// Sensor registration
// ---------------------------------------------------------------------------

void OpcUaServer::setSensors(const std::vector<std::unique_ptr<Sensor>>& sensors) {
    sensors_.clear();
    published_.clear();

    for (const auto& s : sensors) {
        sensors_.push_back(s.get());
        published_.push_back({
            s->name(),
            s->unit(),
            s->read(),
            s->isCritical(s->read())
        });
    }

    log("Registered " + std::to_string(sensors_.size()) + " sensors in address space:");
    for (const auto& p : published_) {
        log("  • VehicleSensors/" + p.name + "  (" + p.unit + ")");
    }
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

bool OpcUaServer::start() {
    if (running_.load()) {
        return true;
    }

    running_ = true;
    worker_ = std::thread(&OpcUaServer::serverLoop, this);

    log("Server started on " + endpoint());
    log("Connect with any OPC UA client (UaExpert, Prosys, asyncua, etc.)");
    log("Note: current build uses the simulation backend.");
    log("      Replace with open62541 for a real OPC UA endpoint.");
    return true;
}

void OpcUaServer::stop() {
    if (!running_.load()) {
        return;
    }
    running_ = false;
    if (worker_.joinable()) {
        worker_.join();
    }
    log("Server stopped");
}

std::string OpcUaServer::endpoint() const {
    return "opc.tcp://0.0.0.0:" + std::to_string(port_);
}

// ---------------------------------------------------------------------------
// Data update
// ---------------------------------------------------------------------------

void OpcUaServer::updateFromSensors() {
    if (sensors_.size() != published_.size()) {
        return;
    }

    for (std::size_t i = 0; i < sensors_.size(); ++i) {
        const double v = sensors_[i]->read();
        published_[i].value = v;
        published_[i].critical = sensors_[i]->isCritical(v);
    }
}

// ---------------------------------------------------------------------------
// Background loop (simulation backend)
// ---------------------------------------------------------------------------

void OpcUaServer::serverLoop() {
    using namespace std::chrono_literals;

    // In a real open62541 backend this would be:
    //   while (running_) {
    //       UA_Server_run_iterate(server, true);
    //   }
    //
    // Here we just periodically print the address-space snapshot so the
    // demo is visible without an external client.

    int tick = 0;
    while (running_.load()) {
        updateFromSensors();

        if (tick % 5 == 0) {   // every ~5 seconds
            log("--- Address space snapshot ---");
            for (const auto& p : published_) {
                std::string line = "  " + p.name + " = "
                                 + std::to_string(p.value).substr(0, 6)
                                 + " " + p.unit;
                if (p.critical) {
                    line += "  [CRITICAL]";
                }
                log(line);
            }
            log("------------------------------");
        }

        ++tick;
        std::this_thread::sleep_for(1s);
    }
}
