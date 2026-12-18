cmake_minimum_required(VERSION 3.16)
project(CAN_Project LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_C_STANDARD 99)

# Include directories
set(CAN_SOURCE_DIR ${CMAKE_SOURCE_DIR}/src/src)
set(CAN_INCLUDE_DIR ${CMAKE_SOURCE_DIR}/include/include)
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

# ------------------------------------------------------------------
# OPC UA server library (C++) – simulation backend
# ------------------------------------------------------------------
add_library(opcua STATIC ${CAN_SOURCE_DIR}/opcua/opcua_server.cpp)
target_include_directories(opcua PUBLIC ${CAN_INCLUDE_DIR})
target_link_libraries(opcua PUBLIC sensors)
find_package(Threads REQUIRED)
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
        opcua
)

install(TARGETS CANProject RUNTIME DESTINATION bin)
