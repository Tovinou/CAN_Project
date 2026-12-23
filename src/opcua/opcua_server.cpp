#include "opcua_server.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <iostream>
#include <iterator>
#include <mutex>
#include <stdexcept>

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

void OpcUaServer::setDataModel(const vcc::core::DataModel& dataModel) {
    if (running_.load()) throw std::logic_error("Stop OPC UA simulation before replacing its data model");
    dataModel_ = &dataModel;
    updateFromDataModel();

    log("Registered " + std::to_string(published_.size()) + " process variables in address space:");
    for (const auto& p : published_) {
        log("  • " + p.id + "  (" + p.unit + ")");
    }
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

bool OpcUaServer::start() {
    if (running_.load()) {
        return true;
    }
    if (!dataModel_ || worker_.joinable()) {
        log("Cannot start without a configured data model or after an unjoined run");
        return false;
    }

    running_ = true;
    worker_ = std::thread(&OpcUaServer::serverLoop, this);

    log("Server started on " + endpoint());
    log("Local simulation only; no OPC UA network listener is active.");
    return true;
}

void OpcUaServer::stop() {
    const bool wasRunning = running_.exchange(false);
    if (worker_.joinable()) {
        worker_.join();
    }
    if (wasRunning) log("Server stopped");
}

std::string OpcUaServer::endpoint() const {
    return "simulation://opcua/" + std::to_string(port_);
}

// ---------------------------------------------------------------------------
// Data update
// ---------------------------------------------------------------------------

void OpcUaServer::updateFromDataModel() {
    if (!dataModel_) return;

    const auto variables = dataModel_->snapshot();
    std::uint16_t criticalFlags = 0;
    for (const auto& variable : variables) {
        if (variable.id == "vehicle.status.critical_sensor_flags" &&
            variable.quality == vcc::domain::DataQuality::Good &&
            variable.value >= 0.0 && variable.value <= 65535.0) {
            criticalFlags = static_cast<std::uint16_t>(variable.value);
        }
    }

    static const std::array<std::string, 4> sensorIds{{
        "vehicle.engine.coolant_temperature",
        "vehicle.speed",
        "vehicle.battery.voltage",
        "vehicle.fuel.level",
    }};

    published_.clear();
    for (const auto& variable : variables) {
        if (variable.id == "vehicle.status.critical_sensor_flags") continue;
        bool critical = false;
        const auto sensor = std::find(sensorIds.begin(), sensorIds.end(), variable.id);
        if (sensor != sensorIds.end()) {
            const auto bit = static_cast<std::size_t>(std::distance(sensorIds.begin(), sensor));
            critical = (criticalFlags & (1u << bit)) != 0;
        }
        published_.push_back({variable.id, variable.name, variable.unit, variable.value,
                              critical, variable.quality});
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
        updateFromDataModel();

        if (tick % 5 == 0) {   // every ~5 seconds
            log("--- Address space snapshot ---");
            for (const auto& p : published_) {
                std::string line = "  " + p.name + " = "
                                 + std::to_string(p.value).substr(0, 6)
                                 + " " + p.unit;
                if (p.critical) {
                    line += "  [CRITICAL]";
                }
                if (p.quality != vcc::domain::DataQuality::Good) {
                    line += "  [QUALITY NOT GOOD]";
                }
                log(line);
            }
            log("------------------------------");
        }

        ++tick;
        std::this_thread::sleep_for(1s);
    }
}
