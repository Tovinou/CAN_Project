#include "j1939.h"
#include "canopen.h"
#include "transport.hpp"
#include "sensors.hpp"
#include "modbus_client.hpp"
#include "modbus_rtu_client.hpp"
#include "modbus_tcp_server.hpp"
#include "opcua_server.hpp"
#include "core/data_model.hpp"
#include "application/vehicle_application.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#endif

// ---------------------------------------------------------------------------
// Demo: J1939
// ---------------------------------------------------------------------------
static void demoJ1939() {
    std::cout << "=== J1939 Demo ===\n";

    uint8_t data[8] = {0x01, 0xF4, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00};
    j1939_send_message(0x18FF50E5, data, 8);

    uint32_t id = 0;
    uint8_t recv[8] = {0};
    uint8_t len = 0;
    j1939_receive_message(&id, recv, &len);

    std::cout << "-----------------\n\n";
}

// ---------------------------------------------------------------------------
// Demo: CANopen
// ---------------------------------------------------------------------------
static void demoCanopen() {
    std::cout << "=== CANopen Demo ===\n";

    uint8_t data[8] = {0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00};
    canopen_send_message(0x180, data, 8);

    uint32_t id = 0;
    uint8_t recv[8] = {0};
    uint8_t len = 0;
    canopen_receive_message(&id, recv, &len);

    std::cout << "-------------------\n\n";
}

// ---------------------------------------------------------------------------
// Demo: Transport layers
// ---------------------------------------------------------------------------
static void demoTransport() {
    std::cout << "=== Transport Demo ===\n";

    UartTransport uart(9600);
    CanTransport can(0x100);
    ModbusRtuTransport modbus(1);

    std::cout << "\n--- " << uart.name() << " ---\n";
    sendTemperature(uart, 50.0);

    std::cout << "\n--- " << can.name() << " ---\n";
    sendTemperature(can, 50.0);

    std::cout << "\n--- " << modbus.name() << " ---\n";
    sendTemperature(modbus, 50.0);

    std::cout << "--------------------\n\n";
}

// ---------------------------------------------------------------------------
// Demo: Sensors + Dashboard
// ---------------------------------------------------------------------------
static std::vector<std::unique_ptr<Sensor>> makeDemoSensors() {
    std::vector<std::unique_ptr<Sensor>> sensors;
    sensors.push_back(std::make_unique<EngineTemperatureSensor>(95.0));
    sensors.push_back(std::make_unique<SpeedSensor>(120.5));
    sensors.push_back(std::make_unique<BatterySensor>(12.4));
    sensors.push_back(std::make_unique<FuelSensor>(75.0));
    return sensors;
}

static void populateDataModel(vcc::core::DataModel& dataModel,
                              const std::vector<std::unique_ptr<Sensor>>& sensors) {
    static const std::array<std::string, 4> criticalSensorIds{{
        "vehicle.engine.coolant_temperature",
        "vehicle.speed",
        "vehicle.battery.voltage",
        "vehicle.fuel.level",
    }};

    std::uint16_t criticalFlags = 0;
    for (const auto& sensor : sensors) {
        const auto variable = sensor->toProcessVariable();
        const auto criticalSensor = std::find(
            criticalSensorIds.begin(), criticalSensorIds.end(), variable.id);
        if (criticalSensor != criticalSensorIds.end() && sensor->isCritical(variable.value)) {
            const auto bit = static_cast<std::size_t>(
                std::distance(criticalSensorIds.begin(), criticalSensor));
            criticalFlags = static_cast<std::uint16_t>(criticalFlags | (1u << bit));
        }
        dataModel.publish(variable);
    }

    dataModel.publish({
        "vehicle.status.critical_sensor_flags",
        "Critical Sensor Flags",
        static_cast<double>(criticalFlags),
        "bitmask",
        vcc::domain::ValueType::UInt16,
        vcc::domain::DataQuality::Good,
        vcc::domain::AccessMode::ReadOnly,
        std::chrono::system_clock::now()
    });
}

static void demoSensors() {
    std::cout << "=== Sensor Dashboard ===\n";
    const auto sensors = makeDemoSensors();
    printDashboard(sensors);
    std::cout << "----------------------\n\n";
}

static void demoCoreServices() {
    std::cout << "=== Core Device and Command Services ===\n";
    vcc::application::VehicleApplication application;
    const auto offlineResult = application.setSpeedSetpoint(80.0);
    std::cout << "Offline command: " << offlineResult.message << '\n';
    application.start();
    const auto onlineResult = application.setSpeedSetpoint(80.0);
    std::cout << "Online command: " << onlineResult.message << '\n';
    application.stop();
    std::cout << "-------------------------------\n\n";
}

// ---------------------------------------------------------------------------
// Demo: OPC UA Server (simulation backend)
// ---------------------------------------------------------------------------
static void demoOpcUa() {
    std::cout << "=== OPC UA Server Demo ===\n";

    const auto sensors = makeDemoSensors();
    vcc::core::DataModel dataModel;
    populateDataModel(dataModel, sensors);

    OpcUaServer server(4840);
    server.setDataModel(dataModel);
    server.start();

    // Run for a few seconds then stop
    std::this_thread::sleep_for(std::chrono::seconds(3));
    server.stop();

    std::cout << "---------------------\n\n";
}

static int runModbusServer(const std::string& bindAddress, std::uint16_t port) {
    const auto sensors = makeDemoSensors();
    vcc::core::DataModel dataModel;
    populateDataModel(dataModel, sensors);
    ModbusTcpServer server(dataModel, bindAddress, port);
    server.start();
    std::cout << "Read-only Modbus TCP server listening on " << bindAddress << ':'
              << server.port() << " (input registers, function 0x04)\n"
              << "Press Ctrl+C to stop.\n";
    while (server.isRunning()) std::this_thread::sleep_for(std::chrono::milliseconds(250));
    return 0;
}

static void printInputRegisters(const std::vector<std::uint16_t>& registers) {
    std::cout << "Read " << registers.size() << " input registers:";
    for (std::size_t index = 0; index < registers.size(); ++index) {
        std::cout << "\n  " << index << ": " << registers[index];
    }
    std::cout << '\n';
}

static int runModbusTcpClient(const std::string& host, std::uint16_t port) {
    ModbusTcpClient client;
    client.connect(host, port);
    printInputRegisters(client.readInputRegisters(0, ModbusRegisterMap::kRegisterCount));
    return 0;
}

static int runModbusRtuClient(const std::string& device, unsigned baudRate, std::uint8_t slaveId) {
    ModbusRtuClient client;
    client.setSlaveId(slaveId);
    client.connect(device, baudRate);
    printInputRegisters(client.readInputRegisters(0, ModbusRegisterMap::kRegisterCount));
    return 0;
}

static unsigned parseIntegerArgument(const std::string& argument, unsigned minimum,
                                     unsigned maximum, const std::string& description) {
    std::size_t parsedLength = 0;
    const auto value = std::stoul(argument, &parsedLength, 10);
    if (parsedLength != argument.size() || value < minimum || value > maximum) {
        throw std::invalid_argument(description);
    }
    return static_cast<unsigned>(value);
}

static void printUsage(const char* executable) {
    std::cerr << "Usage:\n"
              << "  " << executable << " --modbus-server [IPv4-address] [port]\n"
              << "  " << executable << " --modbus-client IPv4-address [port]\n"
              << "  " << executable << " --modbus-rtu serial-device [baud] [slave-id]\n"
              << "Default Modbus listener: 127.0.0.1:"
              << ModbusTcpServer::kDefaultPort << " (read-only)\n";
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------
int main(int argc, char* argv[]) {
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif

    if (argc > 1) {
        try {
            const std::string mode(argv[1]);
            if (mode == "--modbus-server" && argc <= 4) {
                const std::string bindAddress = argc > 2 ? argv[2] : "127.0.0.1";
                const auto port = argc > 3
                    ? parseIntegerArgument(argv[3], 1, 65535, "Port must be from 1 to 65535.")
                    : ModbusTcpServer::kDefaultPort;
                return runModbusServer(bindAddress, static_cast<std::uint16_t>(port));
            }
            if (mode == "--modbus-client" && (argc == 3 || argc == 4)) {
                const auto port = argc == 4
                    ? parseIntegerArgument(argv[3], 1, 65535, "Port must be from 1 to 65535.")
                    : ModbusTcpServer::kDefaultPort;
                return runModbusTcpClient(argv[2], static_cast<std::uint16_t>(port));
            }
            if (mode == "--modbus-rtu" && argc >= 3 && argc <= 5) {
                const auto baud = argc > 3
                    ? parseIntegerArgument(argv[3], 1, 115200, "Invalid serial baud rate.")
                    : 9600;
                const auto slave = argc > 4
                    ? parseIntegerArgument(argv[4], 1, 247, "Modbus RTU slave ID must be from 1 to 247.")
                    : 1;
                return runModbusRtuClient(argv[2], baud, static_cast<std::uint8_t>(slave));
            }
            printUsage(argv[0]);
            return 2;
        } catch (const std::exception& error) {
            std::cerr << "Modbus operation failed: " << error.what() << '\n';
            return 1;
        }
    }

    std::cout << "========================================\n";
    std::cout << "  CAN Project – Vehicle Command Center\n";
    std::cout << "========================================\n\n";

    demoJ1939();
    demoCanopen();
    demoTransport();
    demoSensors();
    demoCoreServices();
    demoOpcUa();

    std::cout << "All demos completed.\n";
    return 0;
}
