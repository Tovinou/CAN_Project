#include "application/vehicle_application.hpp"

#include <chrono>
#include <stdexcept>

namespace vcc::application {

VehicleApplication::VehicleApplication()
    : commandManager_(dataModel_), running_(false) {
    dataModel_.publish({
        "vehicle.simulation.speed_setpoint",
        "Simulation Speed Setpoint",
        0.0,
        "km/h",
        vcc::domain::ValueType::Float64,
        vcc::domain::DataQuality::Good,
        vcc::domain::AccessMode::ReadWrite,
        std::chrono::system_clock::now()
    });
    deviceManager_.registerDevice({
        "vehicle.simulation",
        "Vehicle Simulation",
        vcc::domain::DeviceState::Offline,
        {"vehicle.simulation.speed_setpoint"}
    });
    commandManager_.registerCommand(
        "simulation.set_speed",
        "vehicle.simulation.speed_setpoint",
        0.0,
        250.0,
        [this](const vcc::core::DataModel&) {
            const auto device = deviceManager_.find("vehicle.simulation");
            return device && device->state == vcc::domain::DeviceState::Online;
        });
}

void VehicleApplication::start() {
    std::lock_guard<std::mutex> lock(lifecycleMutex_);
    if (!deviceManager_.setState("vehicle.simulation", vcc::domain::DeviceState::Online)) {
        throw std::logic_error("Vehicle simulation device is not registered");
    }
    running_ = true;
}

void VehicleApplication::stop() noexcept {
    std::lock_guard<std::mutex> lock(lifecycleMutex_);
    deviceManager_.setState("vehicle.simulation", vcc::domain::DeviceState::Offline);
    running_ = false;
}

bool VehicleApplication::isRunning() const noexcept {
    std::lock_guard<std::mutex> lock(lifecycleMutex_);
    return running_;
}

vcc::core::CommandResult VehicleApplication::setSpeedSetpoint(double value) {
    std::lock_guard<std::mutex> lock(lifecycleMutex_);
    return commandManager_.execute("simulation.set_speed", value);
}

const vcc::core::DataModel& VehicleApplication::dataModel() const noexcept {
    return dataModel_;
}

const vcc::core::DeviceManager& VehicleApplication::deviceManager() const noexcept {
    return deviceManager_;
}

} // namespace vcc::application