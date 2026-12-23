#ifndef OPCUA_SERVER_HPP
#define OPCUA_SERVER_HPP

#include "core/data_model.hpp"

#include <atomic>
#include <cstdint>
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

    // Publish a shared process-variable model in the simulated address space
    void setDataModel(const vcc::core::DataModel& dataModel);

    // Lifecycle
    bool start();
    void stop();
    std::string endpoint() const;

private:
    struct PublishedVariable {
        std::string id;
        std::string name;
        std::string unit;
        double value;
        bool critical;
        vcc::domain::DataQuality quality;
    };

    void updateFromDataModel();
    void serverLoop();

    uint16_t port_;
    std::atomic<bool> running_{false};
    std::thread worker_;
    const vcc::core::DataModel* dataModel_ = nullptr;
    std::vector<PublishedVariable> published_;
};

#endif /* OPCUA_SERVER_HPP */
