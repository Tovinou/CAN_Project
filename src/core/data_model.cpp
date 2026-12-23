#include "core/data_model.hpp"

#include <algorithm>
#include <cmath>
#include <mutex>
#include <stdexcept>
#include <utility>

namespace vcc::core {

void DataModel::publish(ProcessVariable variable) {
    if (variable.id.empty() || variable.name.empty()) {
        throw std::invalid_argument("Process variable ID and name must not be empty");
    }
    if (variable.quality != DataQuality::Bad && !std::isfinite(variable.value)) {
        throw std::invalid_argument("Good/uncertain process variable values must be finite");
    }
    if (variable.timestamp == Timestamp{}) {
        variable.timestamp = std::chrono::system_clock::now();
    }

    std::unique_lock<std::shared_mutex> lock(mutex_);
    const auto existing = variables_.find(variable.id);
    if (existing != variables_.end()) {
        const auto& registered = existing->second;
        if (registered.name != variable.name || registered.unit != variable.unit ||
            registered.type != variable.type || registered.access != variable.access) {
            throw std::invalid_argument("Process variable metadata cannot change after registration");
        }
    }
    const std::string id = variable.id;
    variables_[id] = std::move(variable);
}

bool DataModel::update(const std::string& id, double value, DataQuality quality,
                       Timestamp timestamp) {
    if (quality != DataQuality::Bad && !std::isfinite(value)) {
        throw std::invalid_argument("Good/uncertain process variable values must be finite");
    }
    if (timestamp == Timestamp{}) timestamp = std::chrono::system_clock::now();

    std::unique_lock<std::shared_mutex> lock(mutex_);
    const auto variable = variables_.find(id);
    if (variable == variables_.end()) return false;
    variable->second.value = value;
    variable->second.quality = quality;
    variable->second.timestamp = timestamp;
    return true;
}

std::optional<DataModel::ProcessVariable> DataModel::read(const std::string& id) const {
    std::shared_lock<std::shared_mutex> lock(mutex_);
    const auto variable = variables_.find(id);
    if (variable == variables_.end()) return std::nullopt;
    return variable->second;
}

std::vector<DataModel::ProcessVariable> DataModel::snapshot() const {
    std::shared_lock<std::shared_mutex> lock(mutex_);
    std::vector<ProcessVariable> variables;
    variables.reserve(variables_.size());
    for (const auto& entry : variables_) variables.push_back(entry.second);
    std::sort(variables.begin(), variables.end(), [](const auto& left, const auto& right) {
        return left.id < right.id;
    });
    return variables;
}

} // namespace vcc::core