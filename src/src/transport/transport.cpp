#include "transport.hpp"

#include <iomanip>
#include <iostream>
#include <sstream>

std::string toHex(const Bytes& data) {
    std::ostringstream out;
    out << std::hex << std::uppercase << std::setfill('0');

    for (std::size_t i = 0; i < data.size(); ++i) {
        if (i > 0) out << ' ';
        out << std::setw(2) << static_cast<int>(data[i]);
    }
    return out.str();
}

std::uint16_t crc16(const Bytes& data) {
    std::uint16_t crc = 0xFFFF;

    for (std::uint8_t b : data) {
        crc ^= b;
        for (int i = 0; i < 8; ++i) {
            crc = (crc & 1)
                ? static_cast<std::uint16_t>((crc >> 1) ^ 0xA001)
                : static_cast<std::uint16_t>(crc >> 1);
        }
    }
    return crc;
}

// ---------------------------------------------------------------------------
// UART
// ---------------------------------------------------------------------------
UartTransport::UartTransport(int baud) : baud_(baud) {}

std::string UartTransport::name() const { return "UART"; }

void UartTransport::send(const Bytes& data) {
    // 8N1 → 10 bits per byte
    const double ms = data.size() * 10.0 * 1000.0 / baud_;

    std::cout << baud_ << " baud: " << toHex(data)
              << " (≈ " << std::fixed << std::setprecision(2) << ms << " ms)\n";
}

// ---------------------------------------------------------------------------
// CAN
// ---------------------------------------------------------------------------
CanTransport::CanTransport(unsigned id) : id_(id) {}

std::string CanTransport::name() const { return "CAN"; }

void CanTransport::send(const Bytes& data) {
    if (data.size() > 8) {
        std::cout << "CAN: max 8 bytes per frame\n";
        return;
    }

    std::cout << "ID 0x" << std::hex << std::uppercase << id_ << std::dec
              << ", DLC=" << data.size() << ": " << toHex(data) << '\n';
}

// ---------------------------------------------------------------------------
// Modbus RTU
// ---------------------------------------------------------------------------
ModbusRtuTransport::ModbusRtuTransport(std::uint8_t slave) : slave_(slave) {}

std::string ModbusRtuTransport::name() const { return "Modbus RTU"; }

void ModbusRtuTransport::send(const Bytes& data) {
    // Function 0x06 – Write Single Register, address 0
    Bytes frame{slave_, 0x06, 0x00, 0x00};
    frame.insert(frame.end(), data.begin(), data.end());

    const std::uint16_t crc = crc16(frame);
    frame.push_back(static_cast<std::uint8_t>(crc & 0xFF));         // low byte first
    frame.push_back(static_cast<std::uint8_t>((crc >> 8) & 0xFF));

    std::cout << toHex(frame) << '\n';
}

// ---------------------------------------------------------------------------
// Helper
// ---------------------------------------------------------------------------
void sendTemperature(Transport& transport, double celsius) {
    // 50.0 °C → 500
    const auto raw = static_cast<std::uint16_t>(celsius * 10.0);
    const Bytes data{
        static_cast<std::uint8_t>(raw >> 8),
        static_cast<std::uint8_t>(raw & 0xFF)
    };
    transport.send(data);
}
