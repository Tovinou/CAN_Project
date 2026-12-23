#ifndef MODBUS_RTU_CLIENT_HPP
#define MODBUS_RTU_CLIENT_HPP

#include "modbus_client.hpp"

#include <atomic>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

enum class ModbusSerialParity {
    None,
    Even,
    Odd
};

class ModbusRtuClient {
public:
    explicit ModbusRtuClient(std::chrono::milliseconds timeout = std::chrono::milliseconds(1000));
    ~ModbusRtuClient();

    ModbusRtuClient(const ModbusRtuClient&) = delete;
    ModbusRtuClient& operator=(const ModbusRtuClient&) = delete;

    void connect(const std::string& device,
                 unsigned baudRate = 9600,
                 ModbusSerialParity parity = ModbusSerialParity::Even,
                 unsigned stopBits = 1);
    void disconnect() noexcept;
    bool isConnected() const noexcept;
    void setSlaveId(std::uint8_t slaveId);
    std::uint8_t slaveId() const noexcept { return slaveId_.load(); }

    std::vector<std::uint16_t> readInputRegisters(std::uint16_t startAddress,
                                                  std::uint16_t quantity);

    static std::vector<std::uint8_t> encodeReadInputRegistersRequest(
        std::uint8_t slaveId, std::uint16_t startAddress, std::uint16_t quantity);
    static std::vector<std::uint16_t> decodeReadInputRegistersResponse(
        const std::vector<std::uint8_t>& frame,
        std::uint8_t slaveId,
        std::uint16_t quantity);
    static std::uint16_t calculateCrc16(const std::vector<std::uint8_t>& bytes) noexcept;

private:
    void disconnectUnlocked() noexcept;

    std::chrono::milliseconds timeout_;
    std::uintptr_t deviceHandle_;
    std::atomic<std::uint8_t> slaveId_;
    std::atomic<bool> connected_;
    std::mutex mutex_;
};

#endif