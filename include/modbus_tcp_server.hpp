#ifndef MODBUS_TCP_SERVER_HPP
#define MODBUS_TCP_SERVER_HPP

#include "core/data_model.hpp"
#include "protocols/modbus/modbus_server.hpp"

#include <array>
#include <atomic>
#include <cstdint>
#include <exception>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

struct ModbusRegisterDescription {
    std::uint16_t address;
    std::string_view variableId;
    std::string_view name;
    std::string_view unit;
    std::uint16_t scale;
    bool signedValue;
};

class ModbusException : public std::exception {
public:
    explicit ModbusException(std::uint8_t code) noexcept : code_(code) {}
    const char* what() const noexcept override { return "Modbus request exception"; }
    std::uint8_t code() const noexcept { return code_; }

private:
    std::uint8_t code_;
};

class ModbusRegisterMap {
public:
    static constexpr std::size_t kRegisterCount = 5;

    static const std::array<ModbusRegisterDescription, kRegisterCount>& definitions();
    static std::vector<std::uint16_t> readInputRegisters(
        const vcc::core::DataModel& dataModel,
        std::uint16_t startAddress,
        std::uint16_t quantity);
};

class ModbusTcpServer : public vcc::protocols::modbus::IModbusServer {
public:
    static constexpr std::uint16_t kDefaultPort = 1502;

    ModbusTcpServer(const vcc::core::DataModel& dataModel,
                    std::string bindAddress = "127.0.0.1",
                    std::uint16_t port = kDefaultPort);
    ~ModbusTcpServer();

    ModbusTcpServer(const ModbusTcpServer&) = delete;
    ModbusTcpServer& operator=(const ModbusTcpServer&) = delete;

    void start() override;
    void stop() noexcept override;
    bool isRunning() const noexcept override;
    std::uint16_t port() const noexcept;

private:
    void serveLoop() noexcept;
    void serveClient(std::uintptr_t clientSocket) noexcept;

    const vcc::core::DataModel& dataModel_;
    std::string bindAddress_;
    std::uint16_t port_;
    std::uintptr_t listenerSocket_;
    std::atomic<bool> running_;
    std::thread worker_;
    bool networkInitialized_;
};

#endif