#ifndef DEVICE_MANAGER_HPP
#define DEVICE_MANAGER_HPP

#include "domain/device.hpp"

#include <optional>
#include <shared_mutex>
#include <string>
#include <vector>
#include <unordered_map>

namespace vcc::core {

class DeviceManager {
public:
    void registerDevice(vcc::domain::Device device);
    bool setState(const std::string& id, vcc::domain::DeviceState state);
    std::optional<vcc::domain::Device> find(const std::string& id) const;
    std::vector<vcc::domain::Device> snapshot() const;

private:
    mutable std::shared_mutex mutex_;
    std::unordered_map<std::string, vcc::domain::Device> devices_;
};

} // namespace vcc::core

#endif