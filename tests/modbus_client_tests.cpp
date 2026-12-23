#include "core/data_model.hpp"
#include "modbus_client.hpp"
#include "modbus_rtu_client.hpp"
#include "modbus_tcp_server.hpp"

#include <chrono>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#ifndef _WIN32
#include <cerrno>
#include <poll.h>
#include <pty.h>
#include <unistd.h>
#endif

namespace {

void require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

void addVariable(vcc::core::DataModel& model, const std::string& id,
                 const std::string& name, double value, const std::string& unit) {
    model.publish({id, name, value, unit, vcc::domain::ValueType::Float64,
                   vcc::domain::DataQuality::Good, vcc::domain::AccessMode::ReadOnly,
                   std::chrono::system_clock::now()});
}

void populateModel(vcc::core::DataModel& model) {
    addVariable(model, "vehicle.engine.coolant_temperature", "Engine Temperature", 95.0, "°C");
    addVariable(model, "vehicle.speed", "Speed", 120.5, "km/h");
    addVariable(model, "vehicle.battery.voltage", "Battery Voltage", 12.4, "V");
    addVariable(model, "vehicle.fuel.level", "Fuel Level", 75.0, "%");
    addVariable(model, "vehicle.status.critical_sensor_flags", "Critical Sensor Flags", 5.0, "bitmask");
}

void testTcpClient() {
    vcc::core::DataModel model;
    populateModel(model);
    ModbusTcpServer server(model, "127.0.0.1", 0);
    server.start();

    ModbusTcpClient client;
    client.connect("127.0.0.1", server.port());
    require(client.isConnected(), "Modbus TCP client did not connect");
    require(client.readInputRegisters(0, 5) ==
                std::vector<std::uint16_t>({950, 1205, 1240, 750, 5}),
            "Modbus TCP client returned incorrect input-register values");

    bool exceptionReceived = false;
    try {
        client.readInputRegisters(5, 1);
    } catch (const ModbusClientException& error) {
        exceptionReceived = error.hasExceptionCode() && error.exceptionCode() == 0x02;
    }
    require(exceptionReceived, "Modbus TCP client did not surface the server's illegal-address exception");
    require(client.isConnected(), "Modbus TCP server exception unexpectedly disconnected the client");

    bool invalidUnitIdRejected = false;
    try {
        client.connect("127.0.0.1", server.port(), 248);
    } catch (const std::invalid_argument&) {
        invalidUnitIdRejected = true;
    }
    require(invalidUnitIdRejected, "Modbus TCP client accepted an out-of-range unit ID");

    client.disconnect();
    require(!client.isConnected(), "Modbus TCP client did not disconnect");
    server.stop();
}

void testRtuCodec() {
    const auto request = ModbusRtuClient::encodeReadInputRegistersRequest(1, 0, 5);
    require(request == std::vector<std::uint8_t>({0x01, 0x04, 0x00, 0x00, 0x00, 0x05, 0x30, 0x09}),
            "Modbus RTU request frame or CRC is incorrect");

    std::vector<std::uint8_t> response{
        0x01, 0x04, 0x0A,
        0x03, 0xB6, 0x04, 0xB5, 0x04, 0xD8, 0x02, 0xEE, 0x00, 0x00
    };
    const auto crc = ModbusRtuClient::calculateCrc16(response);
    response.push_back(static_cast<std::uint8_t>(crc & 0xFF));
    response.push_back(static_cast<std::uint8_t>(crc >> 8));
    require(ModbusRtuClient::decodeReadInputRegistersResponse(response, 1, 5) ==
                std::vector<std::uint16_t>({950, 1205, 1240, 750, 0}),
            "Modbus RTU response decoding returned incorrect values");

    auto invalidCrc = response;
    invalidCrc.back() ^= 0xFF;
    bool crcRejected = false;
    try {
        ModbusRtuClient::decodeReadInputRegistersResponse(invalidCrc, 1, 5);
    } catch (const ModbusClientException&) {
        crcRejected = true;
    }
    require(crcRejected, "Modbus RTU client accepted a response with an invalid CRC");

    std::vector<std::uint8_t> exceptionFrame{0x01, 0x84, 0x02};
    const auto exceptionCrc = ModbusRtuClient::calculateCrc16(exceptionFrame);
    exceptionFrame.push_back(static_cast<std::uint8_t>(exceptionCrc & 0xFF));
    exceptionFrame.push_back(static_cast<std::uint8_t>(exceptionCrc >> 8));
    bool exceptionReceived = false;
    try {
        ModbusRtuClient::decodeReadInputRegistersResponse(exceptionFrame, 1, 1);
    } catch (const ModbusClientException& error) {
        exceptionReceived = error.hasExceptionCode() && error.exceptionCode() == 0x02;
    }
    require(exceptionReceived, "Modbus RTU client did not surface a protocol exception");

    bool invalidRequestRejected = false;
    try {
        ModbusRtuClient::encodeReadInputRegistersRequest(0, 0, 1);
    } catch (const std::invalid_argument&) {
        invalidRequestRejected = true;
    }
    require(invalidRequestRejected, "Modbus RTU client accepted reserved slave ID zero");
}

#ifndef _WIN32
void testRtuSerialIo() {
    int master = -1;
    int slave = -1;
    char deviceName[128]{};
    require(openpty(&master, &slave, deviceName, nullptr, nullptr) == 0,
            "could not create pseudo-terminal for Modbus RTU test");
    close(slave);

    std::exception_ptr emulatorError;
    std::thread emulator([&] {
        try {
            std::vector<std::uint8_t> request(8);
            std::size_t received = 0;
            const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(2);
            while (received < request.size()) {
                const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
                    deadline - std::chrono::steady_clock::now()).count();
                pollfd descriptor{master, POLLIN, 0};
                const int ready = poll(&descriptor, 1, static_cast<int>(remaining));
                if (ready <= 0) throw std::runtime_error("RTU pseudo-slave timed out waiting for request");
                const auto count = read(master, request.data() + received, request.size() - received);
                if (count < 0 && errno == EINTR) continue;
                if (count <= 0) throw std::runtime_error("RTU pseudo-slave could not read request");
                received += static_cast<std::size_t>(count);
            }
            require(request == ModbusRtuClient::encodeReadInputRegistersRequest(1, 0, 5),
                    "RTU serial client sent an incorrect request frame");

            std::vector<std::uint8_t> response{
                0x01, 0x04, 0x0A,
                0x03, 0xB6, 0x04, 0xB5, 0x04, 0xD8, 0x02, 0xEE, 0x00, 0x00
            };
            const auto crc = ModbusRtuClient::calculateCrc16(response);
            response.push_back(static_cast<std::uint8_t>(crc & 0xFF));
            response.push_back(static_cast<std::uint8_t>(crc >> 8));
            std::size_t sent = 0;
            while (sent < response.size()) {
                const auto count = write(master, response.data() + sent, response.size() - sent);
                if (count < 0 && errno == EINTR) continue;
                if (count <= 0) throw std::runtime_error("RTU pseudo-slave could not write response");
                sent += static_cast<std::size_t>(count);
            }
        } catch (...) {
            emulatorError = std::current_exception();
        }
    });

    std::vector<std::uint16_t> values;
    try {
        ModbusRtuClient client(std::chrono::milliseconds(1500));
        client.connect(deviceName, 9600);
        values = client.readInputRegisters(0, 5);
    } catch (...) {
        emulator.join();
        close(master);
        throw;
    }
    emulator.join();
    close(master);
    if (emulatorError) std::rethrow_exception(emulatorError);
    require(values == std::vector<std::uint16_t>({950, 1205, 1240, 750, 0}),
            "RTU serial client returned incorrect values from pseudo-slave");
}
#endif

} // namespace

int main() {
    try {
        testTcpClient();
        testRtuCodec();
#ifndef _WIN32
        testRtuSerialIo();
#endif
        std::cout << "Modbus TCP client and RTU codec tests passed.\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "Modbus client tests failed: " << error.what() << '\n';
        return 1;
    }
}