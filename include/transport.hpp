#ifndef TRANSPORT_HPP
#define TRANSPORT_HPP

#include <cstdint>
#include <string>
#include <vector>

using Bytes = std::vector<std::uint8_t>;

std::string toHex(const Bytes& data);
std::uint16_t crc16(const Bytes& data);

// ---------------------------------------------------------------------------
// Abstract transport
// ---------------------------------------------------------------------------
class Transport {
public:
    virtual ~Transport() = default;
    virtual std::string name() const = 0;
    virtual void send(const Bytes& data) = 0;
};

// ---------------------------------------------------------------------------
// UART transport
// ---------------------------------------------------------------------------
class UartTransport : public Transport {
public:
    explicit UartTransport(int baud = 9600);
    std::string name() const override;
    void send(const Bytes& data) override;
private:
    int baud_;
};

// ---------------------------------------------------------------------------
// CAN transport
// ---------------------------------------------------------------------------
class CanTransport : public Transport {
public:
    explicit CanTransport(unsigned id = 0x100);
    std::string name() const override;
    void send(const Bytes& data) override;
private:
    unsigned id_;
};

// ---------------------------------------------------------------------------
// Modbus RTU transport
// ---------------------------------------------------------------------------
class ModbusRtuTransport : public Transport {
public:
    explicit ModbusRtuTransport(std::uint8_t slave = 1);
    std::string name() const override;
    void send(const Bytes& data) override;
private:
    std::uint8_t slave_;
};

// ---------------------------------------------------------------------------
// Helper
// ---------------------------------------------------------------------------
void sendTemperature(Transport& transport, double celsius);

#endif /* TRANSPORT_HPP */
