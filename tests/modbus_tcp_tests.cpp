#include "modbus_tcp_server.hpp"
#include "core/data_model.hpp"
#include "sensors.hpp"

#include <array>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace {

#ifdef _WIN32
using TestSocket = SOCKET;
constexpr TestSocket kInvalidSocket = INVALID_SOCKET;
void closeTestSocket(TestSocket socket) { closesocket(socket); }
#else
using TestSocket = int;
constexpr TestSocket kInvalidSocket = -1;
void closeTestSocket(TestSocket socket) { close(socket); }
#endif

void require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

std::vector<std::unique_ptr<Sensor>> makeSensors(double temperature = 95.0,
                                                 double speed = 120.5,
                                                 double battery = 12.4,
                                                 double fuel = 75.0) {
    std::vector<std::unique_ptr<Sensor>> sensors;
    sensors.push_back(std::make_unique<EngineTemperatureSensor>(temperature));
    sensors.push_back(std::make_unique<SpeedSensor>(speed));
    sensors.push_back(std::make_unique<BatterySensor>(battery));
    sensors.push_back(std::make_unique<FuelSensor>(fuel));
    return sensors;
}

void addVariable(vcc::core::DataModel& model, const std::string& id,
                 const std::string& name, double value, const std::string& unit,
                 vcc::domain::ValueType type = vcc::domain::ValueType::Float64) {
    model.publish({id, name, value, unit, type, vcc::domain::DataQuality::Good,
                   vcc::domain::AccessMode::ReadOnly, std::chrono::system_clock::now()});
}

void populateModel(vcc::core::DataModel& model, double temperature = 95.0,
                   double speed = 120.5, double battery = 12.4, double fuel = 75.0,
                   std::uint16_t criticalFlags = 0) {
    addVariable(model, "vehicle.engine.coolant_temperature", "Engine Temperature", temperature, "°C");
    addVariable(model, "vehicle.speed", "Speed", speed, "km/h");
    addVariable(model, "vehicle.battery.voltage", "Battery Voltage", battery, "V");
    addVariable(model, "vehicle.fuel.level", "Fuel Level", fuel, "%");
    addVariable(model, "vehicle.status.critical_sensor_flags", "Critical Sensor Flags",
                criticalFlags, "bitmask", vcc::domain::ValueType::UInt16);
}

std::uint16_t readBigEndian16(const std::uint8_t* value) {
    return static_cast<std::uint16_t>((static_cast<std::uint16_t>(value[0]) << 8) | value[1]);
}

bool sendAll(TestSocket socket, const std::vector<std::uint8_t>& bytes) {
    std::size_t sent = 0;
    while (sent < bytes.size()) {
        const auto result = send(socket,
                                 reinterpret_cast<const char*>(bytes.data() + sent),
                                 static_cast<int>(bytes.size() - sent), 0);
        if (result <= 0) return false;
        sent += static_cast<std::size_t>(result);
    }
    return true;
}

bool receiveAll(TestSocket socket, std::uint8_t* bytes, std::size_t length) {
    std::size_t received = 0;
    while (received < length) {
        const auto result = recv(socket, reinterpret_cast<char*>(bytes + received),
                                 static_cast<int>(length - received), 0);
        if (result <= 0) return false;
        received += static_cast<std::size_t>(result);
    }
    return true;
}

std::vector<std::uint8_t> transact(std::uint16_t port, std::uint8_t function,
                                   std::uint16_t address, std::uint16_t quantity) {
    TestSocket socketHandle;
#ifdef _WIN32
    WSADATA data{};
    require(WSAStartup(MAKEWORD(2, 2), &data) == 0, "test WSAStartup failed");
#endif
    socketHandle = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    require(socketHandle != kInvalidSocket, "could not create test client socket");

    sockaddr_in serverAddress{};
    serverAddress.sin_family = AF_INET;
    serverAddress.sin_port = htons(port);
    inet_pton(AF_INET, "127.0.0.1", &serverAddress.sin_addr);
    require(connect(socketHandle, reinterpret_cast<const sockaddr*>(&serverAddress),
                    sizeof(serverAddress)) == 0, "test client could not connect");

    const std::vector<std::uint8_t> request{
        0x12, 0x34, 0x00, 0x00, 0x00, 0x06, 0x01,
        function,
        static_cast<std::uint8_t>(address >> 8), static_cast<std::uint8_t>(address & 0xFF),
        static_cast<std::uint8_t>(quantity >> 8), static_cast<std::uint8_t>(quantity & 0xFF),
    };
    require(sendAll(socketHandle, request), "test request send failed");

    std::array<std::uint8_t, 7> header{};
    require(receiveAll(socketHandle, header.data(), header.size()), "test response header missing");
    const auto length = readBigEndian16(header.data() + 4);
    require(length >= 2 && length <= 254, "invalid response length");
    std::vector<std::uint8_t> response(header.begin(), header.end());
    response.resize(6 + length);
    require(receiveAll(socketHandle, response.data() + 7, length - 1), "test response PDU missing");
    closeTestSocket(socketHandle);
#ifdef _WIN32
    WSACleanup();
#endif
    return response;
}

void testRegisterMap() {
    vcc::core::DataModel model;
    populateModel(model);
    const auto values = ModbusRegisterMap::readInputRegisters(model, 0, 5);
    require(values == std::vector<std::uint16_t>({950, 1205, 1240, 750, 0}),
            "register map scaling or order is incorrect");

    vcc::core::DataModel criticalModel;
    populateModel(criticalModel, 115.0, 10.0, 11.0, 5.0, 0x000D);
    const auto flags = ModbusRegisterMap::readInputRegisters(criticalModel, 4, 1);
    require(flags[0] == 0x000D, "critical flags do not identify critical sensors");

    vcc::core::DataModel negativeTemperature;
    populateModel(negativeTemperature, -5.2);
    const auto signedValue = ModbusRegisterMap::readInputRegisters(negativeTemperature, 0, 1);
    require(signedValue[0] == static_cast<std::uint16_t>(-52),
            "signed temperature was not encoded in two's complement");

    bool invalidRangeRejected = false;
    try {
        ModbusRegisterMap::readInputRegisters(model, 4, 2);
    } catch (const ModbusException& error) {
        invalidRangeRejected = error.code() == 0x02;
    }
    require(invalidRangeRejected, "out-of-map read did not return illegal data address");

    bool invalidQuantityRejected = false;
    try {
        ModbusRegisterMap::readInputRegisters(model, 0, 0);
    } catch (const ModbusException& error) {
        invalidQuantityRejected = error.code() == 0x03;
    }
    require(invalidQuantityRejected, "zero-length read did not return illegal data value");

    vcc::core::DataModel outOfRangeModel;
    populateModel(outOfRangeModel, 95.0, 7000.0);
    bool valueRangeRejected = false;
    try {
        ModbusRegisterMap::readInputRegisters(outOfRangeModel, 1, 1);
    } catch (const ModbusException& error) {
        valueRangeRejected = error.code() == 0x04;
    }
    require(valueRangeRejected, "unrepresentable sensor value was not rejected");

    model.update("vehicle.speed", 120.5, vcc::domain::DataQuality::Bad);
    bool badQualityRejected = false;
    try {
        ModbusRegisterMap::readInputRegisters(model, 1, 1);
    } catch (const ModbusException& error) {
        badQualityRejected = error.code() == 0x04;
    }
    require(badQualityRejected, "bad-quality process variable was exposed as valid data");
}

void testDataModel() {
    vcc::core::DataModel model;
    const auto sensors = makeSensors();
    const auto temperature = sensors.front()->toProcessVariable();
    model.publish(temperature);

    const auto stored = model.read(temperature.id);
    require(stored.has_value() && stored->value == 95.0 && stored->unit == "°C",
            "sensor process variable was not stored correctly");
    require(model.update(temperature.id, 96.0, vcc::domain::DataQuality::Uncertain),
            "registered process variable could not be updated");
    const auto updated = model.read(temperature.id);
    require(updated.has_value() && updated->value == 96.0 &&
            updated->quality == vcc::domain::DataQuality::Uncertain,
            "process variable update did not preserve quality");
    require(!model.update("missing.variable", 1.0, vcc::domain::DataQuality::Good),
            "unknown variable update should report failure");

    bool metadataChangeRejected = false;
    try {
        auto changed = temperature;
        changed.unit = "F";
        model.publish(changed);
    } catch (const std::invalid_argument&) {
        metadataChangeRejected = true;
    }
    require(metadataChangeRejected, "registered process-variable metadata was mutable");
}

void testTcpProtocol() {
    vcc::core::DataModel model;
    populateModel(model);
    ModbusTcpServer server(model, "127.0.0.1", 0);
    server.start();
    require(server.isRunning() && server.port() != 0, "server did not start on an ephemeral port");

    const auto readResponse = transact(server.port(), 0x04, 0, 5);
    require(readResponse.size() == 19 && readResponse[7] == 0x04 && readResponse[8] == 10,
            "read input registers response shape is incorrect");
    require(readBigEndian16(readResponse.data() + 9) == 950 &&
            readBigEndian16(readResponse.data() + 11) == 1205 &&
            readBigEndian16(readResponse.data() + 13) == 1240 &&
            readBigEndian16(readResponse.data() + 15) == 750 &&
            readBigEndian16(readResponse.data() + 17) == 0,
            "server response values do not match the register map");

    const auto addressError = transact(server.port(), 0x04, 4, 2);
    require(addressError[7] == 0x84 && addressError[8] == 0x02,
            "invalid address did not return Modbus exception 0x02");

    const auto quantityError = transact(server.port(), 0x04, 0, 0);
    require(quantityError[7] == 0x84 && quantityError[8] == 0x03,
            "invalid quantity did not return Modbus exception 0x03");

    const auto writeRejected = transact(server.port(), 0x06, 0, 1234);
    require(writeRejected[7] == 0x86 && writeRejected[8] == 0x01,
            "write function was not rejected as unsupported");
    server.stop();
    require(!server.isRunning(), "server did not stop cleanly");
}

} // namespace

int main() {
    try {
        testDataModel();
        testRegisterMap();
        testTcpProtocol();
        std::cout << "Modbus TCP register-map and protocol tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "Modbus TCP test failed: " << error.what() << '\n';
        return 1;
    }
}