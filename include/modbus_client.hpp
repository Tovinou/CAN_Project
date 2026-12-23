#ifndef MODBUS_CLIENT_HPP
#define MODBUS_CLIENT_HPP

#include <atomic>
#include <chrono>
#include <cstdint>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>

class ModbusClientException : public std::runtime_error {
public:
    explicit ModbusClientException(const std::string& message);
    ModbusClientException(const std::string& message, std::uint8_t exceptionCode);

    bool hasExceptionCode() const noexcept;
    std::uint8_t exceptionCode() const noexcept;

private:
    bool hasExceptionCode_;
    std::uint8_t exceptionCode_;
};

class ModbusTcpClient {
public:
    explicit ModbusTcpClient(std::chrono::milliseconds timeout = std::chrono::milliseconds(1000));
    ~ModbusTcpClient();

    ModbusTcpClient(const ModbusTcpClient&) = delete;
    ModbusTcpClient& operator=(const ModbusTcpClient&) = delete;

    void connect(const std::string& host, std::uint16_t port = 1502, std::uint8_t unitId = 1);
    void disconnect() noexcept;
    bool isConnected() const noexcept;
    std::vector<std::uint16_t> readInputRegisters(std::uint16_t startAddress,
                                                  std::uint16_t quantity);

private:
    void disconnectUnlocked() noexcept;

    std::chrono::milliseconds timeout_;
    std::uintptr_t socket_;
    std::uint16_t transactionId_;
    std::uint8_t unitId_;
    std::atomic<bool> connected_;
    std::mutex mutex_;
    bool networkInitialized_;
};

#endif