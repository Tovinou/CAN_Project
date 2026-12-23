#ifndef SENSORS_HPP
#define SENSORS_HPP

#include "domain/process_variable.hpp"

#include <memory>
#include <string>
#include <vector>

// ---------------------------------------------------------------------------
// Abstract sensor
// ---------------------------------------------------------------------------
class Sensor {
public:
    virtual ~Sensor() = default;
    virtual std::string id() const = 0;
    virtual std::string name() const = 0;
    virtual double read() const = 0;
    virtual std::string unit() const = 0;
    virtual bool isCritical(double value) const { (void)value; return false; }
    vcc::domain::ProcessVariable toProcessVariable() const;
};

// ---------------------------------------------------------------------------
// Engine Temperature
// ---------------------------------------------------------------------------
class EngineTemperatureSensor : public Sensor {
public:
    explicit EngineTemperatureSensor(double celsius = 90.0);
    std::string id() const override;
    std::string name() const override;
    double read() const override;
    std::string unit() const override;
    bool isCritical(double value) const override;
private:
    double value_;
};

// ---------------------------------------------------------------------------
// Speed
// ---------------------------------------------------------------------------
class SpeedSensor : public Sensor {
public:
    explicit SpeedSensor(double kmh = 0.0);
    std::string id() const override;
    std::string name() const override;
    double read() const override;
    std::string unit() const override;
private:
    double value_;
};

// ---------------------------------------------------------------------------
// Battery
// ---------------------------------------------------------------------------
class BatterySensor : public Sensor {
public:
    explicit BatterySensor(double volts = 12.6);
    std::string id() const override;
    std::string name() const override;
    double read() const override;
    std::string unit() const override;
    bool isCritical(double value) const override;
private:
    double value_;
};

// ---------------------------------------------------------------------------
// Fuel
// ---------------------------------------------------------------------------
class FuelSensor : public Sensor {
public:
    explicit FuelSensor(double percent = 100.0);
    std::string id() const override;
    std::string name() const override;
    double read() const override;
    std::string unit() const override;
    bool isCritical(double value) const override;
private:
    double value_;
};

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------
void printDashboard(const std::vector<std::unique_ptr<Sensor>>& sensors);

#endif /* SENSORS_HPP */
