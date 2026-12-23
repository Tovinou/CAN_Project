#ifndef VEHICLE_APPLICATION_HPP
#define VEHICLE_APPLICATION_HPP

#include "core/command_manager.hpp"
#include "core/data_model.hpp"
#include "core/device_manager.hpp"

#include <mutex>

namespace vcc::application {

class VehicleApplication {
public:
    VehicleApplication();

    void start();
    void stop() noexcept;
    bool isRunning() const noexcept;
    vcc::core::CommandResult setSpeedSetpoint(double value);

    const vcc::core::DataModel& dataModel() const noexcept;
    const vcc::core::DeviceManager& deviceManager() const noexcept;

private:
    vcc::core::DataModel dataModel_;
    vcc::core::DeviceManager deviceManager_;
    vcc::core::CommandManager commandManager_;
    mutable std::mutex lifecycleMutex_;
    bool running_;
};

} // namespace vcc::application

#endif