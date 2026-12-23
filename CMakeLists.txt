cmake_minimum_required(VERSION 3.16)
project(CAN_Project LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_C_STANDARD 99)

# Include directories
set(CAN_SOURCE_DIR ${CMAKE_SOURCE_DIR}/src)
set(CAN_INCLUDE_DIR ${CMAKE_SOURCE_DIR}/include)
include_directories(${CAN_INCLUDE_DIR})

# ------------------------------------------------------------------
# J1939 library (C)
# ------------------------------------------------------------------
add_library(j1939 STATIC ${CAN_SOURCE_DIR}/j1939/j1939.c)
target_include_directories(j1939 PUBLIC ${CAN_INCLUDE_DIR})

# ------------------------------------------------------------------
# CANopen library (C)
# ------------------------------------------------------------------
add_library(canopen STATIC ${CAN_SOURCE_DIR}/canopen/canopen.c)
target_include_directories(canopen PUBLIC ${CAN_INCLUDE_DIR})

# ------------------------------------------------------------------
# Transport library (C++)
# ------------------------------------------------------------------
add_library(transport STATIC ${CAN_SOURCE_DIR}/transport/transport.cpp)
target_include_directories(transport PUBLIC ${CAN_INCLUDE_DIR})

# ------------------------------------------------------------------
# Sensors library (C++)
# ------------------------------------------------------------------
add_library(sensors STATIC ${CAN_SOURCE_DIR}/sensors/sensors.cpp)
target_include_directories(sensors PUBLIC ${CAN_INCLUDE_DIR})
find_package(Threads REQUIRED)

# ------------------------------------------------------------------
# Shared process-variable model
# ------------------------------------------------------------------
add_library(data_model STATIC ${CAN_SOURCE_DIR}/core/data_model.cpp)
target_include_directories(data_model PUBLIC ${CAN_INCLUDE_DIR})

# ------------------------------------------------------------------
# Core device and command services
# ------------------------------------------------------------------
add_library(core_services STATIC
    ${CAN_SOURCE_DIR}/core/device_manager.cpp
    ${CAN_SOURCE_DIR}/core/command_manager.cpp
)
target_include_directories(core_services PUBLIC ${CAN_INCLUDE_DIR})
target_link_libraries(core_services PUBLIC data_model Threads::Threads)

# ------------------------------------------------------------------
# Application orchestration
# ------------------------------------------------------------------
add_library(vehicle_application STATIC ${CAN_SOURCE_DIR}/application/vehicle_application.cpp)
target_include_directories(vehicle_application PUBLIC ${CAN_INCLUDE_DIR})
target_link_libraries(vehicle_application PUBLIC core_services)

# ------------------------------------------------------------------
# Modbus TCP server (read-only vehicle telemetry)
# ------------------------------------------------------------------
add_library(modbus_tcp STATIC ${CAN_SOURCE_DIR}/modbus/modbus_tcp_server.cpp)
target_include_directories(modbus_tcp PUBLIC ${CAN_INCLUDE_DIR})
target_link_libraries(modbus_tcp PUBLIC data_model Threads::Threads)
if(WIN32)
    target_link_libraries(modbus_tcp PUBLIC ws2_32)
endif()

# ------------------------------------------------------------------
# Modbus TCP and RTU clients
# ------------------------------------------------------------------
add_library(modbus_clients STATIC
    ${CAN_SOURCE_DIR}/modbus/modbus_tcp_client.cpp
    ${CAN_SOURCE_DIR}/modbus/modbus_rtu_client.cpp
)
target_include_directories(modbus_clients PUBLIC ${CAN_INCLUDE_DIR})
target_link_libraries(modbus_clients PUBLIC Threads::Threads)
if(WIN32)
    target_link_libraries(modbus_clients PUBLIC ws2_32)
endif()

# ------------------------------------------------------------------
# OPC UA server library (C++) – simulation backend
# ------------------------------------------------------------------
add_library(opcua STATIC ${CAN_SOURCE_DIR}/opcua/opcua_server.cpp)
target_include_directories(opcua PUBLIC ${CAN_INCLUDE_DIR})
target_link_libraries(opcua PUBLIC data_model)
target_link_libraries(opcua PUBLIC Threads::Threads)

# ------------------------------------------------------------------
# Main executable
# ------------------------------------------------------------------
add_executable(CANProject ${CAN_SOURCE_DIR}/main.cpp)

target_link_libraries(CANProject
    PRIVATE
        j1939
        canopen
        transport
        sensors
        data_model
        core_services
        vehicle_application
        modbus_tcp
        modbus_clients
        opcua
)

install(TARGETS CANProject RUNTIME DESTINATION bin)

include(CTest)
if(BUILD_TESTING)
    add_executable(core_tests tests/core_tests.cpp)
    target_link_libraries(core_tests PRIVATE vehicle_application)
    add_test(NAME core_tests COMMAND core_tests)

    add_executable(modbus_tcp_tests tests/modbus_tcp_tests.cpp)
    target_link_libraries(modbus_tcp_tests PRIVATE modbus_tcp sensors)
    add_test(NAME modbus_tcp_tests COMMAND modbus_tcp_tests)

    add_executable(modbus_client_tests tests/modbus_client_tests.cpp)
    target_link_libraries(modbus_client_tests PRIVATE modbus_tcp modbus_clients)
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
        target_link_libraries(modbus_client_tests PRIVATE util)
    endif()
    add_test(NAME modbus_client_tests COMMAND modbus_client_tests)
endif()
