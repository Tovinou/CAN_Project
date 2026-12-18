#ifndef OPCUA_SERVER_HPP
#define OPCUA_SERVER_HPP

#include "sensors.hpp"

#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <thread>
#include <vector>

// ---------------------------------------------------------------------------
// OPC UA Server – simulation backend
// ---------------------------------------------------------------------------
class OpcUaServer {
public:
    explicit OpcUaServer(uint16_t port = 4840);
    ~OpcUaServer();

    // Register sensors in the address space
    void setSensors(const std::vector<std::unique_ptr<Sensor>>& sensors);

    // Lifecycle
    bool start();
    void stop();
    std::string endpoint() const;

private:
    struct PublishedSensor {
        std::string name;
        std::string unit;
        double value;
        bool critical;
    };

    void updateFromSensors();
    void serverLoop();

    uint16_t port_;
    std::atomic<bool> running_{false};
    std::thread worker_;
    std::vector<const Sensor*> sensors_;
    std::vector<PublishedSensor> published_;
};

#endif /* OPCUA_SERVER_HPP */
