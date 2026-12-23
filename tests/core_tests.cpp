#include "core/command_manager.hpp"
#include "core/device_manager.hpp"
#include "application/vehicle_application.hpp"

#include <chrono>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

void require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

void addVariable(vcc::core::DataModel& model, const std::string& id, double value,
                 vcc::domain::AccessMode access = vcc::domain::AccessMode::ReadWrite,
                 vcc::domain::DataQuality quality = vcc::domain::DataQuality::Good) {
    model.publish({id, id, value, "", vcc::domain::ValueType::Float64, quality, access,
                   std::chrono::system_clock::now()});
}

void testDeviceManager() {
    vcc::core::DeviceManager devices;
    devices.registerDevice({"vehicle.powertrain", "Powertrain", vcc::domain::DeviceState::Offline,
                            {"vehicle.speed", "vehicle.engine.rpm"}});
    devices.registerDevice({"vehicle.chassis", "Chassis", vcc::domain::DeviceState::Online, {}});
    require(devices.setState("vehicle.powertrain", vcc::domain::DeviceState::Online),
            "Device state update failed");
    const auto powertrain = devices.find("vehicle.powertrain");
    require(powertrain && powertrain->state == vcc::domain::DeviceState::Online,
            "Device state was not retained");
    require(!devices.setState("missing", vcc::domain::DeviceState::Faulted),
            "Unknown device state update should fail");
    require(devices.snapshot().front().id == "vehicle.chassis",
            "Device snapshots should be sorted by stable ID");

    bool duplicateRejected = false;
    try {
        devices.registerDevice({"vehicle.powertrain", "Duplicate", vcc::domain::DeviceState::Offline, {}});
    } catch (const std::invalid_argument&) {
        duplicateRejected = true;
    }
    require(duplicateRejected, "Duplicate device registration was accepted");
}

void testCommandValidation() {
    vcc::core::DataModel model;
    addVariable(model, "vehicle.simulation.enabled", 0.0, vcc::domain::AccessMode::ReadOnly);
    addVariable(model, "vehicle.simulation.speed_setpoint", 0.0);
    vcc::core::CommandManager commands(model);
    commands.registerCommand("simulation.set_speed", "vehicle.simulation.speed_setpoint", 0.0, 250.0,
                             [](const vcc::core::DataModel& currentModel) {
                                 const auto enabled = currentModel.read("vehicle.simulation.enabled");
                                 return enabled && enabled->quality == vcc::domain::DataQuality::Good &&
                                        enabled->value == 1.0;
                             });

    require(commands.execute("simulation.set_speed", 80.0).status ==
                vcc::core::CommandStatus::InterlockRejected,
            "Disabled simulation should reject speed commands");
    require(commands.execute("simulation.set_speed", -1.0).status ==
                vcc::core::CommandStatus::InvalidValue,
            "Out-of-range command value was accepted");
    require(commands.execute("missing", 10.0).status == vcc::core::CommandStatus::UnknownCommand,
            "Unknown command was accepted");
    require(commands.execute("simulation.set_speed", std::nan("")).status ==
                vcc::core::CommandStatus::InvalidValue,
            "Non-finite command value was accepted");

    model.update("vehicle.simulation.enabled", 1.0, vcc::domain::DataQuality::Good);
    require(commands.execute("simulation.set_speed", 80.0).accepted(),
            "Valid command was rejected while the simulation interlock was enabled");
    require(model.read("vehicle.simulation.speed_setpoint")->value == 80.0,
            "Accepted command did not update its process variable");

    model.update("vehicle.simulation.speed_setpoint", 80.0, vcc::domain::DataQuality::Uncertain);
    require(commands.execute("simulation.set_speed", 90.0).status ==
                vcc::core::CommandStatus::BadQuality,
            "Command accepted with an uncertain target quality");

    bool readOnlyRejected = false;
    try {
        commands.registerCommand("simulation.write_enabled", "vehicle.simulation.enabled", 0.0, 1.0);
    } catch (const std::invalid_argument&) {
        readOnlyRejected = true;
    }
    require(readOnlyRejected, "Command registration accepted a read-only process variable");
}

void testCommandInterlockFailsClosed() {
    vcc::core::DataModel model;
    addVariable(model, "vehicle.simulation.speed_setpoint", 0.0);
    vcc::core::CommandManager commands(model);
    commands.registerCommand("simulation.set_speed", "vehicle.simulation.speed_setpoint", 0.0, 250.0,
                             [](const vcc::core::DataModel&) -> bool {
                                 throw std::runtime_error("interlock state unavailable");
                             });
    require(commands.execute("simulation.set_speed", 80.0).status ==
                vcc::core::CommandStatus::InterlockRejected,
            "Command was not rejected when its interlock failed");
    require(model.read("vehicle.simulation.speed_setpoint")->value == 0.0,
            "Failed interlock changed the process variable");
}

void testVehicleApplicationLifecycle() {
    vcc::application::VehicleApplication application;
    require(!application.isRunning(), "Vehicle application should begin stopped");
    require(application.setSpeedSetpoint(60.0).status == vcc::core::CommandStatus::InterlockRejected,
            "Vehicle application accepted a command before start");

    application.start();
    require(application.isRunning(), "Vehicle application did not enter the running state");
    require(application.setSpeedSetpoint(60.0).accepted(),
            "Vehicle application rejected a valid simulation command after start");
    require(application.dataModel().read("vehicle.simulation.speed_setpoint")->value == 60.0,
            "Vehicle application did not expose the updated process variable");
    require(application.setSpeedSetpoint(251.0).status == vcc::core::CommandStatus::InvalidValue,
            "Vehicle application accepted a speed above the configured limit");

    application.stop();
    require(!application.isRunning(), "Vehicle application did not stop");
    require(application.setSpeedSetpoint(70.0).status == vcc::core::CommandStatus::InterlockRejected,
            "Vehicle application accepted a command after stop");
}

} // namespace

int main() {
    try {
        testDeviceManager();
        testCommandValidation();
        testCommandInterlockFailsClosed();
        testVehicleApplicationLifecycle();
        std::cout << "Core device and command tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "Core tests failed: " << error.what() << '\n';
        return 1;
    }
}