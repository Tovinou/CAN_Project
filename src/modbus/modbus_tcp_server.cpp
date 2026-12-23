#include "modbus_tcp_server.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <utility>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace {

#ifdef _WIN32
using NativeSocket = SOCKET;
constexpr NativeSocket kInvalidSocket = INVALID_SOCKET;
#else
using NativeSocket = int;
constexpr NativeSocket kInvalidSocket = -1;
#endif

constexpr std::uintptr_t kInvalidSocketHandle = static_cast<std::uintptr_t>(-1);
constexpr std::uint8_t kIllegalFunction = 0x01;
constexpr std::uint8_t kIllegalDataAddress = 0x02;
constexpr std::uint8_t kIllegalDataValue = 0x03;
constexpr std::uint8_t kServerFailure = 0x04;
constexpr std::uint8_t kReadInputRegisters = 0x04;

NativeSocket nativeSocket(std::uintptr_t handle) {
    return static_cast<NativeSocket>(handle);
}

void closeSocket(NativeSocket socket) noexcept {
    if (socket == kInvalidSocket) return;
#ifdef _WIN32
    closesocket(socket);
#else
    close(socket);
#endif
}

void shutdownSocket(NativeSocket socket) noexcept {
    if (socket == kInvalidSocket) return;
#ifdef _WIN32
    shutdown(socket, SD_BOTH);
#else
    shutdown(socket, SHUT_RDWR);
#endif
}

bool receiveExact(NativeSocket socket, std::uint8_t* buffer, std::size_t length) {
    std::size_t received = 0;
    while (received < length) {
        const auto result = recv(socket,
                                reinterpret_cast<char*>(buffer + received),
                                static_cast<int>(length - received),
                                0);
        if (result <= 0) return false;
        received += static_cast<std::size_t>(result);
    }
    return true;
}

bool sendExact(NativeSocket socket, const std::uint8_t* buffer, std::size_t length) {
    std::size_t sent = 0;
    while (sent < length) {
        int flags = 0;
#ifndef _WIN32
#ifdef MSG_NOSIGNAL
        flags = MSG_NOSIGNAL;
#endif
#endif
        const auto result = send(socket,
                                reinterpret_cast<const char*>(buffer + sent),
                                static_cast<int>(length - sent),
                                flags);
        if (result <= 0) return false;
        sent += static_cast<std::size_t>(result);
    }
    return true;
}

std::uint16_t readBigEndian16(const std::uint8_t* value) {
    return static_cast<std::uint16_t>((static_cast<std::uint16_t>(value[0]) << 8) | value[1]);
}

void appendBigEndian16(std::vector<std::uint8_t>& output, std::uint16_t value) {
    output.push_back(static_cast<std::uint8_t>(value >> 8));
    output.push_back(static_cast<std::uint8_t>(value & 0xFF));
}

const vcc::domain::ProcessVariable* findVariable(
    const std::vector<vcc::domain::ProcessVariable>& variables,
    std::string_view id) {
    const auto found = std::find_if(variables.begin(), variables.end(), [id](const auto& variable) {
        return variable.id == id;
    });
    return found == variables.end() ? nullptr : &*found;
}

void setClientTimeouts(NativeSocket socket) {
#ifdef _WIN32
    const DWORD timeout = 1000;
    setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO,
               reinterpret_cast<const char*>(&timeout), sizeof(timeout));
    setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO,
               reinterpret_cast<const char*>(&timeout), sizeof(timeout));
#else
    const timeval timeout{1, 0};
    setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
#endif
}

std::vector<std::uint8_t> makeResponse(const std::array<std::uint8_t, 7>& header,
                                       const std::vector<std::uint8_t>& pdu) {
    std::vector<std::uint8_t> response;
    response.reserve(7 + pdu.size());
    response.insert(response.end(), header.begin(), header.begin() + 4);
    appendBigEndian16(response, static_cast<std::uint16_t>(pdu.size() + 1));
    response.push_back(header[6]);
    response.insert(response.end(), pdu.begin(), pdu.end());
    return response;
}

std::vector<std::uint8_t> makeException(std::uint8_t function, std::uint8_t code) {
    return {static_cast<std::uint8_t>(function | 0x80), code};
}

} // namespace

const std::array<ModbusRegisterDescription, ModbusRegisterMap::kRegisterCount>&
ModbusRegisterMap::definitions() {
    static const std::array<ModbusRegisterDescription, kRegisterCount> registerDefinitions{{
        {0, "vehicle.engine.coolant_temperature", "Engine Temperature", "°C", 10, true},
        {1, "vehicle.speed", "Speed", "km/h", 10, false},
        {2, "vehicle.battery.voltage", "Battery Voltage", "V", 100, false},
        {3, "vehicle.fuel.level", "Fuel Level", "%", 10, false},
        {4, "vehicle.status.critical_sensor_flags", "Critical Sensor Flags", "bitmask", 1, false},
    }};
    return registerDefinitions;
}

std::vector<std::uint16_t> ModbusRegisterMap::readInputRegisters(
    const vcc::core::DataModel& dataModel,
    std::uint16_t startAddress,
    std::uint16_t quantity) {
    if (quantity == 0 || quantity > 125) throw ModbusException(kIllegalDataValue);
    if (startAddress >= kRegisterCount || quantity > kRegisterCount - startAddress) {
        throw ModbusException(kIllegalDataAddress);
    }

    const auto& registerDefinitions = definitions();
    const auto variables = dataModel.snapshot();
    std::vector<std::uint16_t> values;
    values.reserve(quantity);
    for (std::uint16_t offset = 0; offset < quantity; ++offset) {
        const auto& definition = registerDefinitions[startAddress + offset];
        const auto* variable = findVariable(variables, definition.variableId);
        if (!variable || variable->quality != vcc::domain::DataQuality::Good) {
            throw ModbusException(kServerFailure);
        }
        const double scaled = variable->value * definition.scale;
        if (!std::isfinite(scaled)) throw ModbusException(kServerFailure);

        const double minimum = definition.signedValue
            ? static_cast<double>(std::numeric_limits<std::int16_t>::min()) : 0.0;
        const double maximum = definition.signedValue
            ? static_cast<double>(std::numeric_limits<std::int16_t>::max())
            : static_cast<double>(std::numeric_limits<std::uint16_t>::max());
        const double rounded = std::round(scaled);
        if (rounded < minimum || rounded > maximum) throw ModbusException(kServerFailure);
        values.push_back(static_cast<std::uint16_t>(static_cast<std::int64_t>(rounded)));
    }
    return values;
}

ModbusTcpServer::ModbusTcpServer(const vcc::core::DataModel& dataModel,
                                 std::string bindAddress,
                                 std::uint16_t port)
    : dataModel_(dataModel),
      bindAddress_(std::move(bindAddress)),
      port_(port),
      listenerSocket_(kInvalidSocketHandle),
      running_(false),
      networkInitialized_(false) {}

ModbusTcpServer::~ModbusTcpServer() {
    stop();
}

void ModbusTcpServer::start() {
    if (running_.load() || worker_.joinable()) {
        throw std::logic_error("Modbus TCP server must be stopped before it can be started");
    }

#ifdef _WIN32
    WSADATA data{};
    const int startupResult = WSAStartup(MAKEWORD(2, 2), &data);
    if (startupResult != 0) throw std::runtime_error("WSAStartup failed");
    networkInitialized_ = true;
#endif

    const NativeSocket listener = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (listener == kInvalidSocket) {
#ifdef _WIN32
        WSACleanup();
        networkInitialized_ = false;
#endif
        throw std::runtime_error("Could not create Modbus TCP listening socket");
    }

    const int reuseAddress = 1;
    setsockopt(listener, SOL_SOCKET, SO_REUSEADDR,
               reinterpret_cast<const char*>(&reuseAddress), sizeof(reuseAddress));

    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port_);
    if (inet_pton(AF_INET, bindAddress_.c_str(), &address.sin_addr) != 1) {
        closeSocket(listener);
#ifdef _WIN32
        WSACleanup();
        networkInitialized_ = false;
#endif
        throw std::invalid_argument("Modbus bind address must be a valid IPv4 address");
    }

    if (bind(listener, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) != 0 ||
        listen(listener, SOMAXCONN) != 0) {
        closeSocket(listener);
#ifdef _WIN32
        WSACleanup();
        networkInitialized_ = false;
#endif
        throw std::runtime_error("Could not bind/listen on the requested Modbus TCP address");
    }

    sockaddr_in boundAddress{};
#ifdef _WIN32
    int boundAddressLength = sizeof(boundAddress);
#else
    socklen_t boundAddressLength = sizeof(boundAddress);
#endif
    if (getsockname(listener, reinterpret_cast<sockaddr*>(&boundAddress), &boundAddressLength) != 0) {
        closeSocket(listener);
#ifdef _WIN32
        WSACleanup();
        networkInitialized_ = false;
#endif
        throw std::runtime_error("Could not determine the Modbus TCP listening port");
    }

    port_ = ntohs(boundAddress.sin_port);
    listenerSocket_ = static_cast<std::uintptr_t>(listener);
    running_.store(true);
    try {
        worker_ = std::thread(&ModbusTcpServer::serveLoop, this);
    } catch (...) {
        running_.store(false);
        closeSocket(listener);
        listenerSocket_ = kInvalidSocketHandle;
#ifdef _WIN32
        WSACleanup();
        networkInitialized_ = false;
#endif
        throw;
    }
}

void ModbusTcpServer::stop() noexcept {
    running_.store(false);
    const auto listener = listenerSocket_;
    if (listener != kInvalidSocketHandle) {
        shutdownSocket(nativeSocket(listener));
        closeSocket(nativeSocket(listener));
    }
    if (worker_.joinable()) worker_.join();
    listenerSocket_ = kInvalidSocketHandle;
#ifdef _WIN32
    if (networkInitialized_) {
        WSACleanup();
        networkInitialized_ = false;
    }
#endif
}

bool ModbusTcpServer::isRunning() const noexcept {
    return running_.load();
}

std::uint16_t ModbusTcpServer::port() const noexcept {
    return port_;
}

void ModbusTcpServer::serveLoop() noexcept {
    const NativeSocket listener = nativeSocket(listenerSocket_);
    while (running_.load()) {
        fd_set readSet;
        FD_ZERO(&readSet);
        FD_SET(listener, &readSet);
        timeval timeout{0, 100000};
#ifdef _WIN32
        const int ready = select(0, &readSet, nullptr, nullptr, &timeout);
#else
        const int ready = select(listener + 1, &readSet, nullptr, nullptr, &timeout);
#endif
        if (ready == 0) continue;
        if (ready < 0) {
            if (running_.load()) running_.store(false);
            break;
        }

        const NativeSocket client = accept(listener, nullptr, nullptr);
        if (client == kInvalidSocket) {
            if (!running_.load()) break;
            continue;
        }
        setClientTimeouts(client);
        serveClient(static_cast<std::uintptr_t>(client));
        closeSocket(client);
    }
    running_.store(false);
}

void ModbusTcpServer::serveClient(std::uintptr_t clientHandle) noexcept {
    const NativeSocket client = nativeSocket(clientHandle);
    while (running_.load()) {
        std::array<std::uint8_t, 7> header{};
        if (!receiveExact(client, header.data(), header.size())) return;

        const std::uint16_t protocolId = readBigEndian16(header.data() + 2);
        const std::uint16_t length = readBigEndian16(header.data() + 4);
        if (protocolId != 0 || length < 2 || length > 254) return;

        std::vector<std::uint8_t> pdu(length - 1);
        if (!receiveExact(client, pdu.data(), pdu.size()) || pdu.empty()) return;

        std::vector<std::uint8_t> responsePdu;
        const std::uint8_t function = pdu[0];
        if (function != kReadInputRegisters) {
            responsePdu = makeException(function, kIllegalFunction);
        } else if (pdu.size() != 5) {
            responsePdu = makeException(function, kIllegalDataValue);
        } else {
            try {
                const auto startAddress = readBigEndian16(pdu.data() + 1);
                const auto quantity = readBigEndian16(pdu.data() + 3);
                const auto values = ModbusRegisterMap::readInputRegisters(
                    dataModel_, startAddress, quantity);
                responsePdu.reserve(2 + values.size() * 2);
                responsePdu.push_back(function);
                responsePdu.push_back(static_cast<std::uint8_t>(values.size() * 2));
                for (const auto value : values) appendBigEndian16(responsePdu, value);
            } catch (const ModbusException& error) {
                responsePdu = makeException(function, error.code());
            } catch (...) {
                responsePdu = makeException(function, kServerFailure);
            }
        }

        const auto response = makeResponse(header, responsePdu);
        if (!sendExact(client, response.data(), response.size())) return;
    }
}