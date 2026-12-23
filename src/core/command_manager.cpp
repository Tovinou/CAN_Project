#include "core/command_manager.hpp"

#include <cmath>
#include <stdexcept>
#include <utility>

namespace vcc::core {

CommandManager::CommandManager(DataModel& dataModel) : dataModel_(dataModel) {}

void CommandManager::registerCommand(const std::string& commandId,
                                     const std::string& variableId,
                                     double minimum,
                                     double maximum,
                                     Interlock interlock) {
    if (commandId.empty() || variableId.empty()) {
        throw std::invalid_argument("Command and process-variable IDs must not be empty");
    }
    if (!std::isfinite(minimum) || !std::isfinite(maximum) || minimum > maximum) {
        throw std::invalid_argument("Command range must contain finite ordered limits");
    }

    const auto variable = dataModel_.read(variableId);
    if (!variable) throw std::invalid_argument("Command process variable is not registered");
    if (variable->access != vcc::domain::AccessMode::ReadWrite) {
        throw std::invalid_argument("Command process variable is not writable");
    }

    std::lock_guard<std::mutex> lock(mutex_);
    if (!commands_.emplace(commandId, Definition{variableId, minimum, maximum, std::move(interlock)}).second) {
        throw std::invalid_argument("Command is already registered");
    }
}

CommandResult CommandManager::execute(const std::string& commandId, double value) {
    Definition definition;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        const auto command = commands_.find(commandId);
        if (command == commands_.end()) {
            return {CommandStatus::UnknownCommand, "Command is not registered"};
        }
        definition = command->second;
    }

    if (!std::isfinite(value) || value < definition.minimum || value > definition.maximum) {
        return {CommandStatus::InvalidValue, "Command value is outside its valid range"};
    }

    const auto variable = dataModel_.read(definition.variableId);
    if (!variable || variable->access != vcc::domain::AccessMode::ReadWrite) {
        return {CommandStatus::NotWritable, "Command target is missing or not writable"};
    }
    if (variable->quality != vcc::domain::DataQuality::Good) {
        return {CommandStatus::BadQuality, "Command target quality is not good"};
    }
    if (definition.interlock) {
        try {
            if (!definition.interlock(dataModel_)) {
                return {CommandStatus::InterlockRejected, "Command rejected by an interlock"};
            }
        } catch (...) {
            return {CommandStatus::InterlockRejected, "Command interlock evaluation failed"};
        }
    }
    if (!dataModel_.update(definition.variableId, value, vcc::domain::DataQuality::Good)) {
        return {CommandStatus::NotWritable, "Command target is no longer available"};
    }
    return {CommandStatus::Accepted, "Command applied to the simulation model"};
}

} // namespace vcc::core