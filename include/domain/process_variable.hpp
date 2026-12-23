#ifndef PROCESS_VARIABLE_HPP
#define PROCESS_VARIABLE_HPP

#include <chrono>
#include <string>

namespace vcc::domain {

enum class ValueType {
    Boolean,
    Int16,
    UInt16,
    UInt32,
    Float64
};

enum class DataQuality {
    Good,
    Uncertain,
    Bad
};

enum class AccessMode {
    ReadOnly,
    ReadWrite
};

struct ProcessVariable {
    using Timestamp = std::chrono::system_clock::time_point;

    std::string id;
    std::string name;
    double value = 0.0;
    std::string unit;
    ValueType type = ValueType::Float64;
    DataQuality quality = DataQuality::Good;
    AccessMode access = AccessMode::ReadOnly;
    Timestamp timestamp = std::chrono::system_clock::now();
};

} // namespace vcc::domain

#endif