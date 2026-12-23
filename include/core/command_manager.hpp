#ifndef COMMAND_MANAGER_HPP
#define COMMAND_MANAGER_HPP

#include "core/data_model.hpp"

#include <functional>
#include <mutex>
#include <string>
#include <unordered_map>

namespace vcc::core {

enum class CommandStatus {
    Accepted,
    UnknownCommand,
    InvalidValue,
    NotWritable,
    BadQuality,
    InterlockRejected
};

struct CommandResult {
    CommandStatus status;
    std::string message;

    bool accepted() const noexcept { return status == CommandStatus::Accepted; }
};

class CommandManager {
public:
    using Interlock = std::function<bool(const DataModel&)>;

    explicit CommandManager(DataModel& dataModel);

    void registerCommand(const std::string& commandId,
                         const std::string& variableId,
                         double minimum,
                         double maximum,
                         Interlock interlock = {});
    CommandResult execute(const std::string& commandId, double value);

private:
    struct Definition {
        std::string variableId;
        double minimum;
        double maximum;
        Interlock interlock;
    };

    DataModel& dataModel_;
    std::mutex mutex_;
    std::unordered_map<std::string, Definition> commands_;
};

} // namespace vcc::core

#endif