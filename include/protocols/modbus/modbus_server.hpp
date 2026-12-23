#ifndef MODBUS_SERVER_HPP
#define MODBUS_SERVER_HPP

namespace vcc::protocols::modbus {

class IModbusServer {
public:
    virtual ~IModbusServer() = default;
    virtual void start() = 0;
    virtual void stop() noexcept = 0;
    virtual bool isRunning() const noexcept = 0;
};

} // namespace vcc::protocols::modbus

#endif