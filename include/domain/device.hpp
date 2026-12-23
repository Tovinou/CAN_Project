#ifndef DEVICE_HPP
#define DEVICE_HPP

#include <string>
#include <vector>

namespace vcc::domain {

enum class DeviceState {
    Offline,
    Online,
    Faulted
};

struct Device {
    std::string id;
    std::string name;
    DeviceState state = DeviceState::Offline;
    std::vector<std::string> processVariableIds;
};

} // namespace vcc::domain

#endif