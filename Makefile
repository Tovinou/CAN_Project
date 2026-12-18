# Simple Makefile for the CAN Project (with OPC UA integration)
CXX      = g++
CC       = gcc
CXXFLAGS = -std=c++17 -Wall -Wextra -Iinclude/include -pthread
CFLAGS   = -Wall -Wextra -Iinclude/include

SOURCE_DIR = src/src
BUILD_DIR = build

OBJS = $(BUILD_DIR)/main.o \
       $(BUILD_DIR)/transport/transport.o \
       $(BUILD_DIR)/sensors/sensors.o \
       $(BUILD_DIR)/opcua/opcua_server.o \
       $(BUILD_DIR)/j1939/j1939.o \
       $(BUILD_DIR)/canopen/canopen.o

.PHONY: all clean run

all: CANProject

CANProject: $(OBJS)
	$(CXX) $(CXXFLAGS) -o $@ $^

$(BUILD_DIR)/%.o: $(SOURCE_DIR)/%.cpp
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD_DIR)/%.o: $(SOURCE_DIR)/%.c
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -c $< -o $@

run: CANProject
	./CANProject

clean:
	rm -f $(OBJS) CANProject
