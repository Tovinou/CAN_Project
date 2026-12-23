#include "core/device_manager.hpp"

#include <algorithm>
#include <mutex>
#include <stdexcept>
#include <unordered_set>
#include <utility>

namespace vcc::core {

void DeviceManager::registerDevice(vcc::domain::Device device) {
    if (device.id.empty() || device.name.empty()) {
        throw std::invalid_argument("Device ID and name must not be empty");
    }

    std::unordered_set<std::string> variableIds;
    for (const auto& variableId : device.processVariableIds) {
        if (variableId.empty() || !variableIds.insert(variableId).second) {
            throw std::invalid_argument("Device process-variable IDs must be non-empty and unique");
        }
    }

    std::unique_lock<std::shared_mutex> lock(mutex_);
    if (!devices_.emplace(device.id, std::move(device)).second) {
        throw std::invalid_argument("Device is already registered");
    }
}

bool DeviceManager::setState(const std::string& id, vcc::domain::DeviceState state) {
    std::unique_lock<std::shared_mutex> lock(mutex_);
    const auto device = devices_.find(id);
    if (device == devices_.end()) return false;
    device->second.state = state;
    return true;
}

std::optional<vcc::domain::Device> DeviceManager::find(const std::string& id) const {
    std::shared_lock<std::shared_mutex> lock(mutex_);
    const auto device = devices_.find(id);
    if (device == devices_.end()) return std::nullopt;
    return device->second;
}

std::vector<vcc::domain::Device> DeviceManager::snapshot() const {
    std::shared_lock<std::shared_mutex> lock(mutex_);
    std::vector<vcc::domain::Device> devices;
    devices.reserve(devices_.size());
    for (const auto& entry : devices_) devices.push_back(entry.second);
    std::sort(devices.begin(), devices.end(), [](const auto& left, const auto& right) {
        return left.id < right.id;
    });
    return devices;
}

} // namespace vcc::core