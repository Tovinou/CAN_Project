#include "modbus_rtu_client.hpp"

#include <algorithm>
#include <array>
#include <climits>
#include <limits>
#include <stdexcept>
#include <utility>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <cerrno>
#include <fcntl.h>
#include <poll.h>
#include <termios.h>
#include <unistd.h>
#endif

namespace {

constexpr std::uintptr_t kInvalidDeviceHandle = static_cast<std::uintptr_t>(-1);
constexpr std::uint8_t kReadInputRegisters = 0x04;

#ifdef _WIN32
HANDLE nativeHandle(std::uintptr_t handle) {
    return reinterpret_cast<HANDLE>(handle);
}

bool writeExact(HANDLE handle, const std::uint8_t* bytes, std::size_t length) {
    std::size_t written = 0;
    while (written < length) {
        DWORD chunk = 0;
        if (!WriteFile(handle, bytes + written, static_cast<DWORD>(length - written), &chunk, nullptr) ||
            chunk == 0) {
            return false;
        }
        written += chunk;
    }
    return true;
}

bool readExact(HANDLE handle, std::uint8_t* bytes, std::size_t length) {
    std::size_t received = 0;
    while (received < length) {
        DWORD chunk = 0;
        if (!ReadFile(handle, bytes + received, static_cast<DWORD>(length - received), &chunk, nullptr) ||
            chunk == 0) {
            return false;
        }
        received += chunk;
    }
    return true;
}

DWORD serialBaud(unsigned baudRate) {
    switch (baudRate) {
        case 1200: return CBR_1200;
        case 2400: return CBR_2400;
        case 4800: return CBR_4800;
        case 9600: return CBR_9600;
        case 19200: return CBR_19200;
        case 38400: return CBR_38400;
        case 57600: return CBR_57600;
        case 115200: return CBR_115200;
        default: throw std::invalid_argument("Unsupported serial baud rate");
    }
}
#else
int nativeHandle(std::uintptr_t handle) {
    return static_cast<int>(handle);
}

speed_t serialBaud(unsigned baudRate) {
    switch (baudRate) {
        case 1200: return B1200;
        case 2400: return B2400;
        case 4800: return B4800;
        case 9600: return B9600;
        case 19200: return B19200;
        case 38400: return B38400;
#ifdef B57600
        case 57600: return B57600;
#endif
#ifdef B115200
        case 115200: return B115200;
#endif
        default: throw std::invalid_argument("Unsupported serial baud rate");
    }
}

bool waitFor(int fd, short events, std::chrono::steady_clock::time_point deadline) {
    while (true) {
        const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
            deadline - std::chrono::steady_clock::now()).count();
        if (remaining < 0) return false;
        pollfd descriptor{fd, events, 0};
        const int ready = poll(&descriptor, 1, static_cast<int>(std::min<std::int64_t>(remaining, INT_MAX)));
        if (ready > 0) return (descriptor.revents & events) != 0;
        if (ready == 0) return false;
        if (errno != EINTR) return false;
    }
}

bool writeExact(int fd, const std::uint8_t* bytes, std::size_t length,
                std::chrono::steady_clock::time_point deadline) {
    std::size_t written = 0;
    while (written < length) {
        if (!waitFor(fd, POLLOUT, deadline)) return false;
        const auto result = ::write(fd, bytes + written, length - written);
        if (result < 0 && errno == EINTR) continue;
        if (result <= 0) return false;
        written += static_cast<std::size_t>(result);
    }
    return true;
}

bool readExact(int fd, std::uint8_t* bytes, std::size_t length,
               std::chrono::steady_clock::time_point deadline) {
    std::size_t received = 0;
    while (received < length) {
        if (!waitFor(fd, POLLIN, deadline)) return false;
        const auto result = ::read(fd, bytes + received, length - received);
        if (result < 0 && errno == EINTR) continue;
        if (result <= 0) return false;
        received += static_cast<std::size_t>(result);
    }
    return true;
}
#endif

} // namespace

ModbusRtuClient::ModbusRtuClient(std::chrono::milliseconds timeout)
    : timeout_(timeout), deviceHandle_(kInvalidDeviceHandle), slaveId_(1), connected_(false) {
    if (timeout_.count() <= 0 || timeout_ > std::chrono::minutes(5)) {
        throw std::invalid_argument("Modbus RTU timeout must be between 1 ms and 5 minutes");
    }
}

ModbusRtuClient::~ModbusRtuClient() {
    disconnect();
}

void ModbusRtuClient::connect(const std::string& device, unsigned baudRate,
                              ModbusSerialParity parity, unsigned stopBits) {
    if (device.empty()) throw std::invalid_argument("Serial device name is required");
    if (stopBits != 1 && stopBits != 2) throw std::invalid_argument("Serial stop bits must be 1 or 2");

    std::lock_guard<std::mutex> lock(mutex_);
    disconnectUnlocked();
#ifdef _WIN32
    const DWORD baud = serialBaud(baudRate);
    std::string path = device;
    if (path.rfind("\\\\.\\", 0) != 0 && path.size() >= 4 && path.substr(0, 3) == "COM") {
        path = "\\\\.\\" + path;
    }
    HANDLE handle = CreateFileA(path.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                                OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) {
        throw ModbusClientException("Could not open serial device " + device);
    }

    DCB settings{};
    settings.DCBlength = sizeof(settings);
    if (!GetCommState(handle, &settings)) {
        CloseHandle(handle);
        throw ModbusClientException("Could not read serial port configuration");
    }
    settings.BaudRate = baud;
    settings.ByteSize = 8;
    settings.fBinary = TRUE;
    settings.fParity = parity != ModbusSerialParity::None;
    settings.Parity = parity == ModbusSerialParity::Even ? EVENPARITY
                    : parity == ModbusSerialParity::Odd ? ODDPARITY : NOPARITY;
    settings.StopBits = stopBits == 2 ? TWOSTOPBITS : ONESTOPBIT;
    settings.fOutxCtsFlow = FALSE;
    settings.fOutxDsrFlow = FALSE;
    settings.fDtrControl = DTR_CONTROL_ENABLE;
    settings.fRtsControl = RTS_CONTROL_ENABLE;
    if (!SetCommState(handle, &settings)) {
        CloseHandle(handle);
        throw ModbusClientException("Could not configure serial port");
    }
    COMMTIMEOUTS timeouts{};
    timeouts.ReadIntervalTimeout = MAXDWORD;
    timeouts.ReadTotalTimeoutConstant = static_cast<DWORD>(timeout_.count());
    timeouts.WriteTotalTimeoutConstant = static_cast<DWORD>(timeout_.count());
    if (!SetCommTimeouts(handle, &timeouts)) {
        CloseHandle(handle);
        throw ModbusClientException("Could not configure serial port timeouts");
    }
    PurgeComm(handle, PURGE_RXCLEAR | PURGE_TXCLEAR);
    deviceHandle_ = reinterpret_cast<std::uintptr_t>(handle);
#else
    const speed_t baud = serialBaud(baudRate);
    const int fd = ::open(device.c_str(), O_RDWR | O_NOCTTY | O_NONBLOCK);
    if (fd < 0) throw ModbusClientException("Could not open serial device " + device);

    termios settings{};
    if (tcgetattr(fd, &settings) != 0) {
        close(fd);
        throw ModbusClientException("Could not read serial port configuration");
    }
    cfmakeraw(&settings);
    settings.c_cflag &= static_cast<tcflag_t>(~(CSIZE | PARENB | PARODD | CSTOPB));
    settings.c_cflag |= static_cast<tcflag_t>(CS8 | CLOCAL | CREAD);
    if (parity != ModbusSerialParity::None) {
        settings.c_cflag |= PARENB;
        settings.c_iflag |= INPCK;
        if (parity == ModbusSerialParity::Odd) settings.c_cflag |= PARODD;
    }
    if (stopBits == 2) settings.c_cflag |= CSTOPB;
    settings.c_cc[VMIN] = 0;
    settings.c_cc[VTIME] = 0;
    if (cfsetispeed(&settings, baud) != 0 || cfsetospeed(&settings, baud) != 0 ||
        tcsetattr(fd, TCSANOW, &settings) != 0) {
        close(fd);
        throw ModbusClientException("Could not configure serial port");
    }
    tcflush(fd, TCIOFLUSH);
    deviceHandle_ = static_cast<std::uintptr_t>(fd);
#endif
    connected_ = true;
}

void ModbusRtuClient::disconnect() noexcept {
    std::lock_guard<std::mutex> lock(mutex_);
    disconnectUnlocked();
}

void ModbusRtuClient::disconnectUnlocked() noexcept {
    connected_.store(false);
    if (deviceHandle_ == kInvalidDeviceHandle) return;
#ifdef _WIN32
    CloseHandle(nativeHandle(deviceHandle_));
#else
    close(nativeHandle(deviceHandle_));
#endif
    deviceHandle_ = kInvalidDeviceHandle;
}

bool ModbusRtuClient::isConnected() const noexcept {
    return connected_.load();
}

void ModbusRtuClient::setSlaveId(std::uint8_t slaveId) {
    if (slaveId == 0 || slaveId > 247) throw std::invalid_argument("Modbus RTU slave ID must be from 1 to 247");
    std::lock_guard<std::mutex> lock(mutex_);
    slaveId_.store(slaveId);
}

std::vector<std::uint8_t> ModbusRtuClient::encodeReadInputRegistersRequest(
    std::uint8_t slaveId, std::uint16_t startAddress, std::uint16_t quantity) {
    if (slaveId == 0 || slaveId > 247) throw std::invalid_argument("Modbus RTU slave ID must be from 1 to 247");
    if (quantity == 0 || quantity > 125) {
        throw std::invalid_argument("Modbus input-register quantity must be from 1 to 125");
    }
    std::vector<std::uint8_t> frame{
        slaveId, kReadInputRegisters,
        static_cast<std::uint8_t>(startAddress >> 8), static_cast<std::uint8_t>(startAddress & 0xFF),
        static_cast<std::uint8_t>(quantity >> 8), static_cast<std::uint8_t>(quantity & 0xFF)
    };
    const auto crc = calculateCrc16(frame);
    frame.push_back(static_cast<std::uint8_t>(crc & 0xFF));
    frame.push_back(static_cast<std::uint8_t>(crc >> 8));
    return frame;
}

std::vector<std::uint16_t> ModbusRtuClient::decodeReadInputRegistersResponse(
    const std::vector<std::uint8_t>& frame, std::uint8_t slaveId, std::uint16_t quantity) {
    if (quantity == 0 || quantity > 125) throw std::invalid_argument("Invalid input-register quantity");
    if (frame.size() < 5) throw ModbusClientException("Modbus RTU response is too short");
    if (frame[0] != slaveId) throw ModbusClientException("Modbus RTU response has an unexpected slave ID");
    const auto receivedCrc = static_cast<std::uint16_t>(frame[frame.size() - 2] |
                                (static_cast<std::uint16_t>(frame.back()) << 8));
    if (calculateCrc16(std::vector<std::uint8_t>(frame.begin(), frame.end() - 2)) != receivedCrc) {
        throw ModbusClientException("Modbus RTU response CRC is invalid");
    }
    if (frame[1] == static_cast<std::uint8_t>(kReadInputRegisters | 0x80)) {
        if (frame.size() != 5) throw ModbusClientException("Malformed Modbus RTU exception response");
        throw ModbusClientException("Modbus RTU server returned an exception", frame[2]);
    }
    if (frame[1] != kReadInputRegisters ||
        frame.size() != static_cast<std::size_t>(5 + quantity * 2) ||
        frame[2] != quantity * 2) {
        throw ModbusClientException("Malformed Modbus RTU input-register response");
    }
    std::vector<std::uint16_t> values;
    values.reserve(quantity);
    for (std::size_t offset = 3; offset < frame.size() - 2; offset += 2) {
        values.push_back(static_cast<std::uint16_t>(
            (static_cast<std::uint16_t>(frame[offset]) << 8) | frame[offset + 1]));
    }
    return values;
}

std::uint16_t ModbusRtuClient::calculateCrc16(const std::vector<std::uint8_t>& bytes) noexcept {
    std::uint16_t crc = 0xFFFF;
    for (const auto byte : bytes) {
        crc ^= byte;
        for (int bit = 0; bit < 8; ++bit) {
            crc = (crc & 1) ? static_cast<std::uint16_t>((crc >> 1) ^ 0xA001)
                            : static_cast<std::uint16_t>(crc >> 1);
        }
    }
    return crc;
}

std::vector<std::uint16_t> ModbusRtuClient::readInputRegisters(
    std::uint16_t startAddress, std::uint16_t quantity) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!connected_.load()) throw ModbusClientException("Modbus RTU client is not connected");
    const auto slaveId = slaveId_.load();
    const auto request = encodeReadInputRegistersRequest(slaveId, startAddress, quantity);
    const auto deadline = std::chrono::steady_clock::now() + timeout_;
#ifdef _WIN32
    const HANDLE handle = nativeHandle(deviceHandle_);
    if (!writeExact(handle, request.data(), request.size())) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU request write failed or timed out");
    }
    std::array<std::uint8_t, 2> prefix{};
    if (!readExact(handle, prefix.data(), prefix.size())) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response timed out or serial read failed");
    }
    if (prefix[1] == static_cast<std::uint8_t>(kReadInputRegisters | 0x80)) {
        std::vector<std::uint8_t> frame(5);
        frame[0] = prefix[0];
        frame[1] = prefix[1];
        if (!readExact(handle, frame.data() + 2, 3)) {
            disconnectUnlocked();
            throw ModbusClientException("Modbus RTU exception response timed out");
        }
        return decodeReadInputRegistersResponse(frame, slaveId, quantity);
    }
    std::uint8_t byteCount = 0;
    if (!readExact(handle, &byteCount, 1)) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response byte count timed out");
    }
    if (byteCount != quantity * 2) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response byte count does not match the request");
    }
    std::vector<std::uint8_t> frame(5 + byteCount);
    frame[0] = prefix[0];
    frame[1] = prefix[1];
    frame[2] = byteCount;
    if (!readExact(handle, frame.data() + 3, byteCount + 2)) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response body timed out or serial read failed");
    }
#else
    const int fd = nativeHandle(deviceHandle_);
    tcflush(fd, TCIFLUSH);
    if (!writeExact(fd, request.data(), request.size(), deadline) || tcdrain(fd) != 0) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU request write failed or timed out");
    }
    std::array<std::uint8_t, 2> prefix{};
    if (!readExact(fd, prefix.data(), prefix.size(), deadline)) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response timed out or serial read failed");
    }
    if (prefix[1] == static_cast<std::uint8_t>(kReadInputRegisters | 0x80)) {
        std::vector<std::uint8_t> frame(5);
        frame[0] = prefix[0];
        frame[1] = prefix[1];
        if (!readExact(fd, frame.data() + 2, 3, deadline)) {
            disconnectUnlocked();
            throw ModbusClientException("Modbus RTU exception response timed out");
        }
        return decodeReadInputRegistersResponse(frame, slaveId, quantity);
    }
    std::uint8_t byteCount = 0;
    if (!readExact(fd, &byteCount, 1, deadline)) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response byte count timed out");
    }
    if (byteCount != quantity * 2) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response byte count does not match the request");
    }
    std::vector<std::uint8_t> frame(5 + byteCount);
    frame[0] = prefix[0];
    frame[1] = prefix[1];
    frame[2] = byteCount;
    if (!readExact(fd, frame.data() + 3, byteCount + 2, deadline)) {
        disconnectUnlocked();
        throw ModbusClientException("Modbus RTU response body timed out or serial read failed");
    }
#endif
    return decodeReadInputRegistersResponse(frame, slaveId, quantity);
}