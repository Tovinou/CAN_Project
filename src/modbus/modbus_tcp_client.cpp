#include "modbus_client.hpp"

#include <array>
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
constexpr std::uint8_t kReadInputRegisters = 0x04;

NativeSocket nativeSocket(std::uintptr_t socket) {
    return static_cast<NativeSocket>(socket);
}

void closeSocket(NativeSocket socket) noexcept {
    if (socket == kInvalidSocket) return;
#ifdef _WIN32
    closesocket(socket);
#else
    close(socket);
#endif
}

bool sendExact(NativeSocket socket, const std::uint8_t* bytes, std::size_t length) {
    std::size_t sent = 0;
    while (sent < length) {
        int flags = 0;
#ifndef _WIN32
#ifdef MSG_NOSIGNAL
        flags = MSG_NOSIGNAL;
#endif
#endif
        const auto result = send(socket, reinterpret_cast<const char*>(bytes + sent),
                                 static_cast<int>(length - sent), flags);
        if (result < 0) {
#ifndef _WIN32
            if (errno == EINTR) continue;
#endif
            return false;
        }
        if (result == 0) return false;
        sent += static_cast<std::size_t>(result);
    }
    return true;
}

bool receiveExact(NativeSocket socket, std::uint8_t* bytes, std::size_t length) {
    std::size_t received = 0;
    while (received < length) {
        const auto result = recv(socket, reinterpret_cast<char*>(bytes + received),
                                 static_cast<int>(length - received), 0);
        if (result < 0) {
#ifndef _WIN32
            if (errno == EINTR) continue;
#endif
            return false;
        }
        if (result == 0) return false;
        received += static_cast<std::size_t>(result);
    }
    return true;
}

void setTimeouts(NativeSocket socket, std::chrono::milliseconds timeout) {
#ifdef _WIN32
    const auto milliseconds = static_cast<DWORD>(timeout.count());
    if (setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO,
                   reinterpret_cast<const char*>(&milliseconds), sizeof(milliseconds)) != 0 ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO,
                   reinterpret_cast<const char*>(&milliseconds), sizeof(milliseconds)) != 0) {
        throw ModbusClientException("Could not configure Modbus TCP socket timeouts");
    }
#else
    const auto duration = std::chrono::duration_cast<std::chrono::microseconds>(timeout);
    timeval value{};
    value.tv_sec = static_cast<decltype(value.tv_sec)>(duration.count() / 1000000);
    value.tv_usec = static_cast<decltype(value.tv_usec)>(duration.count() % 1000000);
    if (setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, &value, sizeof(value)) != 0 ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &value, sizeof(value)) != 0) {
        throw ModbusClientException("Could not configure Modbus TCP socket timeouts");
    }
#endif
}

std::uint16_t readBigEndian16(const std::uint8_t* bytes) {
    return static_cast<std::uint16_t>((static_cast<std::uint16_t>(bytes[0]) << 8) | bytes[1]);
}

void appendBigEndian16(std::array<std::uint8_t, 12>& bytes, std::size_t offset,
                       std::uint16_t value) {
    bytes[offset] = static_cast<std::uint8_t>(value >> 8);
    bytes[offset + 1] = static_cast<std::uint8_t>(value & 0xFF);
}

} // namespace

ModbusClientException::ModbusClientException(const std::string& message)
    : std::runtime_error(message), hasExceptionCode_(false), exceptionCode_(0) {}

ModbusClientException::ModbusClientException(const std::string& message,
                                             std::uint8_t exceptionCode)
    : std::runtime_error(message), hasExceptionCode_(true), exceptionCode_(exceptionCode) {}

bool ModbusClientException::hasExceptionCode() const noexcept {
    return hasExceptionCode_;
}

std::uint8_t ModbusClientException::exceptionCode() const noexcept {
    return exceptionCode_;
}

ModbusTcpClient::ModbusTcpClient(std::chrono::milliseconds timeout)
    : timeout_(timeout),
      socket_(kInvalidSocketHandle),
      transactionId_(0),
      unitId_(1),
      connected_(false),
      networkInitialized_(false) {
    if (timeout_.count() <= 0 || timeout_ > std::chrono::minutes(5)) {
        throw std::invalid_argument("Modbus TCP timeout must be between 1 ms and 5 minutes");
    }
}

ModbusTcpClient::~ModbusTcpClient() {
    disconnect();
}

void ModbusTcpClient::connect(const std::string& host, std::uint16_t port, std::uint8_t unitId) {
    if (host.empty() || port == 0) throw std::invalid_argument("Modbus TCP host and port are required");
    if (unitId == 0 || unitId > 247) {
        throw std::invalid_argument("Modbus TCP unit ID must be from 1 to 247");
    }

    std::lock_guard<std::mutex> lock(mutex_);
    disconnectUnlocked();
#ifdef _WIN32
    WSADATA data{};
    if (WSAStartup(MAKEWORD(2, 2), &data) != 0) {
        throw ModbusClientException("WSAStartup failed for Modbus TCP client");
    }
    networkInitialized_ = true;
#endif

    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    if (inet_pton(AF_INET, host.c_str(), &address.sin_addr) != 1) {
        disconnectUnlocked();
        throw std::invalid_argument("Modbus TCP client currently requires an IPv4 address");
    }

    const NativeSocket socket = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (socket == kInvalidSocket) {
        disconnectUnlocked();
        throw ModbusClientException("Could not create Modbus TCP client socket");
    }
    if (::connect(socket, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) != 0) {
        closeSocket(socket);
        disconnectUnlocked();
        throw ModbusClientException("Could not connect to Modbus TCP server");
    }

    try {
        setTimeouts(socket, timeout_);
    } catch (...) {
        closeSocket(socket);
        disconnectUnlocked();
        throw;
    }
    socket_ = static_cast<std::uintptr_t>(socket);
    unitId_ = unitId;
    connected_.store(true);
}

void ModbusTcpClient::disconnect() noexcept {
    std::lock_guard<std::mutex> lock(mutex_);
    disconnectUnlocked();
}

void ModbusTcpClient::disconnectUnlocked() noexcept {
    connected_.store(false);
    if (socket_ != kInvalidSocketHandle) {
        closeSocket(nativeSocket(socket_));
        socket_ = kInvalidSocketHandle;
    }
#ifdef _WIN32
    if (networkInitialized_) {
        WSACleanup();
        networkInitialized_ = false;
    }
#endif
}

bool ModbusTcpClient::isConnected() const noexcept {
    return connected_.load();
}

std::vector<std::uint16_t> ModbusTcpClient::readInputRegisters(
    std::uint16_t startAddress, std::uint16_t quantity) {
    if (quantity == 0 || quantity > 125) {
        throw std::invalid_argument("Modbus input-register quantity must be from 1 to 125");
    }

    std::lock_guard<std::mutex> lock(mutex_);
    if (!connected_.load()) throw ModbusClientException("Modbus TCP client is not connected");

    const std::uint16_t transaction = ++transactionId_;
    std::array<std::uint8_t, 12> request{{
        static_cast<std::uint8_t>(transaction >> 8), static_cast<std::uint8_t>(transaction & 0xFF),
        0, 0, 0, 6, unitId_, kReadInputRegisters, 0, 0, 0, 0
    }};
    appendBigEndian16(request, 8, startAddress);
    appendBigEndian16(request, 10, quantity);

    const NativeSocket socket = nativeSocket(socket_);
    if (!sendExact(socket, request.data(), request.size())) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus TCP request send failed or timed out");
    }

    std::array<std::uint8_t, 7> header{};
    if (!receiveExact(socket, header.data(), header.size())) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus TCP response header timed out or connection closed");
    }

    const auto responseTransaction = readBigEndian16(header.data());
    const auto protocol = readBigEndian16(header.data() + 2);
    const auto length = readBigEndian16(header.data() + 4);
    if (responseTransaction != transaction || protocol != 0 || header[6] != unitId_ ||
        length < 3 || length > 253) {
        disconnectUnlocked();
        throw ModbusClientException("Invalid Modbus TCP response header");
    }

    std::vector<std::uint8_t> pdu(length - 1);
    if (!receiveExact(socket, pdu.data(), pdu.size())) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus TCP response body timed out or connection closed");
    }

    if (pdu[0] == static_cast<std::uint8_t>(kReadInputRegisters | 0x80)) {
        if (pdu.size() != 2) {
            disconnectUnlocked();
            throw ModbusClientException("Malformed Modbus TCP exception response");
        }
        throw ModbusClientException("Modbus TCP server returned an exception", pdu[1]);
    }
    if (pdu[0] != kReadInputRegisters || pdu.size() != static_cast<std::size_t>(2 + quantity * 2) ||
        pdu[1] != quantity * 2) {
        disconnectUnlocked();
        throw ModbusClientException("Malformed Modbus TCP input-register response");
    }

    std::vector<std::uint16_t> values;
    values.reserve(quantity);
    for (std::size_t offset = 2; offset < pdu.size(); offset += 2) {
        values.push_back(readBigEndian16(pdu.data() + offset));
    }
    return values;
}