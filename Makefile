# Simple Makefile for the CAN Project (with OPC UA integration)
CXX      = g++
CC       = gcc
CXXFLAGS = -std=c++17 -Wall -Wextra -Iinclude/include -pthread
CFLAGS   = -Wall -Wextra -Iinclude/include
ifeq ($(OS),Windows_NT)
LDLIBS += -lws2_32
endif
ifeq ($(shell uname -s),Linux)
LDLIBS += -lutil
endif

SOURCE_DIR = src/src
BUILD_DIR = build

OBJS = $(BUILD_DIR)/main.o \
       $(BUILD_DIR)/transport/transport.o \
       $(BUILD_DIR)/sensors/sensors.o \
       $(BUILD_DIR)/core/data_model.o \
       $(BUILD_DIR)/core/device_manager.o \
       $(BUILD_DIR)/core/command_manager.o \
       $(BUILD_DIR)/application/vehicle_application.o \
       $(BUILD_DIR)/modbus/modbus_tcp_server.o \
       $(BUILD_DIR)/modbus/modbus_tcp_client.o \
       $(BUILD_DIR)/modbus/modbus_rtu_client.o \
       $(BUILD_DIR)/opcua/opcua_server.o \
       $(BUILD_DIR)/j1939/j1939.o \
       $(BUILD_DIR)/canopen/canopen.o

.PHONY: all clean run test

all: CANProject

CANProject: $(OBJS)
	$(CXX) $(CXXFLAGS) -o $@ $^ $(LDLIBS)

$(BUILD_DIR)/%.o: $(SOURCE_DIR)/%.cpp
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD_DIR)/%.o: $(SOURCE_DIR)/%.c
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -c $< -o $@

run: CANProject
	./CANProject

$(BUILD_DIR)/modbus_tcp_tests: tests/modbus_tcp_tests.cpp $(BUILD_DIR)/modbus/modbus_tcp_server.o $(BUILD_DIR)/sensors/sensors.o $(BUILD_DIR)/core/data_model.o
	$(CXX) $(CXXFLAGS) -o $@ $^ $(LDLIBS)

$(BUILD_DIR)/modbus_client_tests: tests/modbus_client_tests.cpp $(BUILD_DIR)/modbus/modbus_tcp_server.o $(BUILD_DIR)/modbus/modbus_tcp_client.o $(BUILD_DIR)/modbus/modbus_rtu_client.o $(BUILD_DIR)/core/data_model.o
	$(CXX) $(CXXFLAGS) -o $@ $^ $(LDLIBS)

$(BUILD_DIR)/core_tests: tests/core_tests.cpp $(BUILD_DIR)/application/vehicle_application.o $(BUILD_DIR)/core/device_manager.o $(BUILD_DIR)/core/command_manager.o $(BUILD_DIR)/core/data_model.o
	$(CXX) $(CXXFLAGS) -o $@ $^ $(LDLIBS)

test: $(BUILD_DIR)/core_tests $(BUILD_DIR)/modbus_tcp_tests
	./$(BUILD_DIR)/core_tests
	./$(BUILD_DIR)/modbus_tcp_tests
	$(MAKE) $(BUILD_DIR)/modbus_client_tests
	./$(BUILD_DIR)/modbus_client_tests

clean:
	rm -f $(OBJS) $(BUILD_DIR)/core_tests $(BUILD_DIR)/modbus_tcp_tests $(BUILD_DIR)/modbus_client_tests CANProject
