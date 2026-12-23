#ifndef DATA_MODEL_HPP
#define DATA_MODEL_HPP

#include "domain/process_variable.hpp"

#include <optional>
#include <shared_mutex>
#include <string>
#include <unordered_map>
#include <vector>

namespace vcc::core {

class DataModel {
public:
    using ProcessVariable = vcc::domain::ProcessVariable;
    using DataQuality = vcc::domain::DataQuality;
    using Timestamp = ProcessVariable::Timestamp;

    void publish(ProcessVariable variable);
    bool update(const std::string& id, double value, DataQuality quality,
                Timestamp timestamp = Timestamp{});
    std::optional<ProcessVariable> read(const std::string& id) const;
    std::vector<ProcessVariable> snapshot() const;

private:
    mutable std::shared_mutex mutex_;
    std::unordered_map<std::string, ProcessVariable> variables_;
};

} // namespace vcc::core

#endif