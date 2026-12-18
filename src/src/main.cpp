#include "j1939.h"
#include "canopen.h"
#include "transport.hpp"
#include "sensors.hpp"
#include "opcua_server.hpp"

#include <iostream>
#include <memory>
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
static void demoSensors() {
    std::cout << "=== Sensor Dashboard ===\n";

    std::vector<std::unique_ptr<Sensor>> sensors;
    sensors.push_back(std::make_unique<EngineTemperatureSensor>(95.0));
    sensors.push_back(std::make_unique<SpeedSensor>(120.5));
    sensors.push_back(std::make_unique<BatterySensor>(12.4));
    sensors.push_back(std::make_unique<FuelSensor>(75.0));

    printDashboard(sensors);
    std::cout << "----------------------\n\n";
}

// ---------------------------------------------------------------------------
// Demo: OPC UA Server (simulation backend)
// ---------------------------------------------------------------------------
static void demoOpcUa() {
    std::cout << "=== OPC UA Server Demo ===\n";

    std::vector<std::unique_ptr<Sensor>> sensors;
    sensors.push_back(std::make_unique<EngineTemperatureSensor>(95.0));
    sensors.push_back(std::make_unique<SpeedSensor>(120.5));
    sensors.push_back(std::make_unique<BatterySensor>(12.4));
    sensors.push_back(std::make_unique<FuelSensor>(75.0));

    OpcUaServer server(4840);
    server.setSensors(sensors);
    server.start();

    // Run for a few seconds then stop
    std::this_thread::sleep_for(std::chrono::seconds(3));
    server.stop();

    std::cout << "---------------------\n\n";
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------
int main() {
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif
    std::cout << "========================================\n";
    std::cout << "  CAN Project – Vehicle Command Center\n";
    std::cout << "========================================\n\n";

    demoJ1939();
    demoCanopen();
    demoTransport();
    demoSensors();
    demoOpcUa();

    std::cout << "All demos completed.\n";
    return 0;
}
