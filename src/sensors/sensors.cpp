#include "sensors.hpp"

#include <iomanip>
#include <iostream>
#include <chrono>

vcc::domain::ProcessVariable Sensor::toProcessVariable() const {
    return {
        id(),
        name(),
        read(),
        unit(),
        vcc::domain::ValueType::Float64,
        vcc::domain::DataQuality::Good,
        vcc::domain::AccessMode::ReadOnly,
        std::chrono::system_clock::now()
    };
}

// ---------------------------------------------------------------------------
// Engine Temperature
// ---------------------------------------------------------------------------
EngineTemperatureSensor::EngineTemperatureSensor(double celsius) : value_(celsius) {}

std::string EngineTemperatureSensor::id() const { return "vehicle.engine.coolant_temperature"; }
std::string EngineTemperatureSensor::name() const { return "Engine Temperature"; }
double EngineTemperatureSensor::read() const { return value_; }
std::string EngineTemperatureSensor::unit() const { return "°C"; }
bool EngineTemperatureSensor::isCritical(double v) const { return v > 110.0; }

// ---------------------------------------------------------------------------
// Speed
// ---------------------------------------------------------------------------
SpeedSensor::SpeedSensor(double kmh) : value_(kmh) {}

std::string SpeedSensor::id() const { return "vehicle.speed"; }
std::string SpeedSensor::name() const { return "Speed"; }
double SpeedSensor::read() const { return value_; }
std::string SpeedSensor::unit() const { return "km/h"; }

// ---------------------------------------------------------------------------
// Battery
// ---------------------------------------------------------------------------
BatterySensor::BatterySensor(double volts) : value_(volts) {}

std::string BatterySensor::id() const { return "vehicle.battery.voltage"; }
std::string BatterySensor::name() const { return "Battery Voltage"; }
double BatterySensor::read() const { return value_; }
std::string BatterySensor::unit() const { return "V"; }
bool BatterySensor::isCritical(double v) const { return v < 11.5; }

// ---------------------------------------------------------------------------
// Fuel
// ---------------------------------------------------------------------------
FuelSensor::FuelSensor(double percent) : value_(percent) {}

std::string FuelSensor::id() const { return "vehicle.fuel.level"; }
std::string FuelSensor::name() const { return "Fuel Level"; }
double FuelSensor::read() const { return value_; }
std::string FuelSensor::unit() const { return "%"; }
bool FuelSensor::isCritical(double v) const { return v < 10.0; }

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------
void printDashboard(const std::vector<std::unique_ptr<Sensor>>& sensors) {
    std::cout << std::fixed << std::setprecision(1);

    for (const auto& s : sensors) {
        const double v = s->read();

        std::cout << std::left  << std::setw(20) << s->name()
                  << std::right << std::setw(7)  << v
                  << ' ' << s->unit();

        if (s->isCritical(v)) {
            std::cout << "   WARNING";
        }
        std::cout << '\n';
    }
}
