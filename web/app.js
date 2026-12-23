/**
 * Vehicle Command Center – modern gauges + CAN simulation
 * Sensors via HTTP API or local physics simulation
 */

const API_URL = "/api/sensors";
const TAU = Math.PI * 2;

// ---------- Simulation state ----------
const Sim = {
  t: 0,
  speed: 82,
  rpm: 2100,
  temp: 92,
  fuel: 48,
  batt: 13.6,
  oil: 2.8,
  throttle: 28,
  gear: "D",
  odo: 12458.3,
  trip: 42.6,
  frames: 0,
  errors: 0,
  useRemote: true,
};

const history = { rpm: [], speed: [] };

// ---------- Canvas gauge engine ----------
function drawGauge(canvas, opts) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  const cx = w / 2, cy = h / 2;
  const r = Math.min(w, h) * 0.42;
  const start = Math.PI * 0.75;
  const sweep = Math.PI * 1.5;
  const pct = Math.max(0, Math.min(1, (opts.value - opts.min) / (opts.max - opts.min)));

  ctx.clearRect(0, 0, w, h);

  // Track
  ctx.beginPath();
  ctx.arc(cx, cy, r, start, start + sweep);
  ctx.strokeStyle = "rgba(255,255,255,0.06)";
  ctx.lineWidth = opts.thick || 14;
  ctx.lineCap = "round";
  ctx.stroke();

  // Progress
  const grad = ctx.createLinearGradient(0, 0, w, h);
  if (opts.danger && pct > 0.85) {
    grad.addColorStop(0, "#f87171");
    grad.addColorStop(1, "#ef4444");
  } else if (opts.warn && pct > 0.7) {
    grad.addColorStop(0, "#fbbf24");
    grad.addColorStop(1, "#f59e0b");
  } else {
    grad.addColorStop(0, opts.colorA || "#3d8bfd");
    grad.addColorStop(1, opts.colorB || "#22d3ee");
  }
  ctx.beginPath();
  ctx.arc(cx, cy, r, start, start + sweep * pct);
  ctx.strokeStyle = grad;
  ctx.lineWidth = opts.thick || 14;
  ctx.lineCap = "round";
  ctx.stroke();

  // Ticks
  const ticks = opts.ticks || 9;
  for (let i = 0; i <= ticks; i++) {
    const a = start + (sweep * i) / ticks;
    const inner = r - (opts.thick || 14) / 2 - 6;
    const outer = inner - (i % 2 === 0 ? 10 : 5);
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer);
    ctx.lineTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
    ctx.strokeStyle = "rgba(255,255,255,0.15)";
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }

  // Needle
  const na = start + sweep * pct;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(na);
  ctx.beginPath();
  ctx.moveTo(0, -4);
  ctx.lineTo(r - 20, 0);
  ctx.lineTo(0, 4);
  ctx.closePath();
  ctx.fillStyle = "#eef2f8";
  ctx.shadowColor = "rgba(0,0,0,0.5)";
  ctx.shadowBlur = 6;
  ctx.fill();
  ctx.restore();

  // Hub
  ctx.beginPath();
  ctx.arc(cx, cy, 8, 0, TAU);
  ctx.fillStyle = "#1e293b";
  ctx.fill();
  ctx.beginPath();
  ctx.arc(cx, cy, 4, 0, TAU);
  ctx.fillStyle = opts.colorB || "#22d3ee";
  ctx.fill();

  // Value text
  ctx.fillStyle = "#eef2f8";
  ctx.font = `600 ${opts.fontSize || 32}px Orbitron, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const display = opts.decimals != null ? opts.value.toFixed(opts.decimals) : Math.round(opts.value);
  ctx.fillText(String(display), cx, cy + r * 0.35);
  ctx.fillStyle = "#8b9bb0";
  ctx.font = "500 11px Inter, sans-serif";
  ctx.fillText(opts.unit || "", cx, cy + r * 0.35 + 18);
  ctx.fillStyle = "#64748b";
  ctx.font = "600 10px Inter, sans-serif";
  ctx.letterSpacing = "0.12em";
  ctx.fillText((opts.label || "").toUpperCase(), cx, cy - r * 0.25);
}

function renderGauges() {
  const tempDanger = Sim.temp > 110;
  const fuelLow = Sim.fuel < 15;
  const battLow = Sim.batt < 12;

  drawGauge(document.getElementById("gauge-speed"), {
    value: Sim.speed, min: 0, max: 220, unit: "km/h", label: "Speed · OBD 0D",
    colorA: "#3b82f6", colorB: "#22d3ee", thick: 16, fontSize: 36
  });
  drawGauge(document.getElementById("gauge-temp"), {
    value: Sim.temp, min: 40, max: 130, unit: "°C", label: "Temp · OBD 05",
    colorA: "#f97316", colorB: "#fbbf24", thick: 16, fontSize: 36,
    danger: tempDanger, warn: Sim.temp > 100, decimals: 0
  });
  drawGauge(document.getElementById("gauge-fuel"), {
    value: Sim.fuel, min: 0, max: 100, unit: "%", label: "Fuel · OBD 2F",
    colorA: "#22c55e", colorB: "#34d399", thick: 12, fontSize: 22,
    danger: fuelLow, warn: Sim.fuel < 25, decimals: 0
  });
  drawGauge(document.getElementById("gauge-batt"), {
    value: Sim.batt, min: 11, max: 15, unit: "V", label: "Batt",
    colorA: "#a78bfa", colorB: "#c4b5fd", thick: 12, fontSize: 22,
    danger: battLow, warn: Sim.batt < 12.4, decimals: 1
  });
}

// ---------- Sensor update ----------
async function fetchSensors() {
  const t0 = performance.now();
  if (Sim.useRemote) {
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 350);
      const res = await fetch(API_URL, { signal: ctrl.signal });
      clearTimeout(timer);
      if (res.ok) {
        const d = await res.json();
        const sensors = Array.isArray(d.sensors)
          ? Object.fromEntries(d.sensors.map(sensor => [sensor.id, sensor]))
          : d.sensors || d;
        Sim.speed = sensors.speed?.value ?? d.speed ?? Sim.speed;
        Sim.rpm = sensors.rpm?.value ?? d.rpm ?? Sim.rpm;
        Sim.temp = sensors.engine_temp?.value ?? d.engineTemp ?? Sim.temp;
        Sim.fuel = sensors.fuel_level?.value ?? d.fuel ?? Sim.fuel;
        Sim.batt = sensors.battery_voltage?.value ?? d.battery ?? Sim.batt;
        Sim.throttle = sensors.throttle?.value ?? Sim.throttle;
        Sim.oil = sensors.oil_pressure?.value ?? Sim.oil;
        Sim.gear = d.gear ?? Sim.gear;
        const source = document.getElementById("api-src");
        if (source) source.textContent = d.data_source === "modbus" ? "Modbus TCP" : "HTTP API :8080";
        const latency = document.getElementById("api-lat");
        if (latency) latency.textContent = Math.round(performance.now() - t0) + " ms";
        return;
      }
    } catch (_) {
      Sim.useRemote = false;
      document.getElementById("api-src").textContent = "LOCAL SIM";
      logSys("Sensor API offline — local physics simulation", "warn");
    }
  }

  // Local physics
  Sim.t += 0.1;
  const t = Sim.t;
  Sim.throttle = 20 + 25 * Math.sin(t * 0.15) + 10 * Math.sin(t * 0.41);
  Sim.throttle = Math.max(0, Math.min(100, Sim.throttle));
  Sim.speed = 60 + 35 * Math.sin(t * 0.08) + 12 * Math.sin(t * 0.19);
  Sim.speed = Math.max(0, Math.min(210, Sim.speed));
  Sim.rpm = 800 + Sim.speed * 28 + Sim.throttle * 18 + 80 * Math.sin(t * 0.3);
  const targetTemp = 82 + Sim.speed * 0.18 + Sim.throttle * 0.12;
  Sim.temp += (targetTemp - Sim.temp) * 0.06;
  if (Math.floor(t * 10) % 120 === 0) Sim.temp += 4;
  Sim.fuel = Math.max(0, 52 - t * 0.035 + 0.4 * Math.sin(t * 0.05));
  Sim.batt = Math.max(11.1, Math.min(14.4, 13.7 - t * 0.0012 + 0.04 * Math.sin(t * 0.12)));
  Sim.oil = 2.2 + 0.9 * (Sim.rpm / 5000) + 0.1 * Math.sin(t * 0.2);
  Sim.odo += Sim.speed / 36000;
  Sim.trip += Sim.speed / 36000;
  Sim.gear = Sim.speed < 5 ? "N" : Sim.speed < 40 ? "D" : "D";
}

function updateSideMetrics() {
  document.getElementById("rpm-val").textContent = Math.round(Sim.rpm);
  document.getElementById("coolant-val").textContent = Sim.temp.toFixed(0);
  document.getElementById("oil-val").textContent = Sim.oil.toFixed(1);
  document.getElementById("throttle-val").textContent = Math.round(Sim.throttle);
  document.getElementById("batt-side").textContent = Sim.batt.toFixed(1);
  document.getElementById("gear").textContent = Sim.gear;
  document.getElementById("odo").textContent = Math.floor(Sim.odo).toLocaleString();
  document.getElementById("trip").textContent = Sim.trip.toFixed(1);

  const coolPct = Math.max(0, Math.min(100, ((Sim.temp - 40) / 90) * 100));
  const oilPct = Math.max(0, Math.min(100, (Sim.oil / 5) * 100));
  const thrPct = Sim.throttle;
  const cb = document.getElementById("coolant-bar");
  cb.style.width = coolPct + "%";
  cb.className = "bar-fill " + (Sim.temp > 110 ? "danger" : Sim.temp > 100 ? "" : "ok");
  document.getElementById("oil-bar").style.width = oilPct + "%";
  document.getElementById("throttle-bar").style.width = thrPct + "%";

  // Warnings
  const warns = [];
  if (Sim.temp > 110) warns.push("OVERHEAT");
  else if (Sim.temp > 100) warns.push("HIGH TEMP");
  if (Sim.fuel < 10) warns.push("LOW FUEL");
  else if (Sim.fuel < 20) warns.push("FUEL LOW");
  if (Sim.batt < 11.5) warns.push("BATT CRIT");
  else if (Sim.batt < 12.2) warns.push("BATT LOW");

  document.getElementById("warn-icons").innerHTML =
    warns.map(w => `<span class="warn-icon">${w}</span>`).join("");

  const al = document.getElementById("alert-list");
  if (warns.length === 0) {
    al.innerHTML = `<div class="metric-label">Alerts</div><div class="alert-empty">All systems nominal</div>`;
  } else {
    al.innerHTML = `<div class="metric-label">Alerts</div>` +
      warns.map(w => `<div class="alert-item">⚠ ${w}</div>`).join("");
  }
}

// ---------- CAN simulation view ----------
const CAN_SIGNALS = [
  { id: "0x7E8", name: "Coolant", unit: "°C", pid: "05", service: "01" },
  { id: "0x7E8", name: "RPM", unit: "rpm", pid: "0C", service: "01" },
  { id: "0x7E8", name: "Speed", unit: "km/h", pid: "0D", service: "01" },
  { id: "0x7E8", name: "Throttle", unit: "%", pid: "11", service: "01" },
  { id: "0x7E8", name: "FuelLevel", unit: "%", pid: "2F", service: "01" },
  { id: "0x18FF50E5", name: "J1939 Temp", unit: "°C", pid: null },
  { id: "0x0CF00400", name: "J1939 EEC1", unit: "rpm", pid: null },
];

function randHex(n) {
  let s = "";
  for (let i = 0; i < n; i++) s += Math.floor(Math.random() * 256).toString(16).padStart(2, "0").toUpperCase();
  return s.match(/.{1,2}/g).join(" ");
}

function pushCanFrame(id, data) {
  Sim.frames++;
  const log = document.getElementById("can-log");
  const line = document.createElement("div");
  line.className = "frame";
  const ts = (performance.now() / 1000).toFixed(3);
  line.innerHTML = `<span class="t">${ts}</span>  <span class="id">${id}</span>  [8]  <span class="data">${data}</span>`;
  log.prepend(line);
  while (log.children.length > 50) log.removeChild(log.lastChild);

  document.getElementById("can-fps").textContent = Math.round(8 + Math.random() * 12);
  document.getElementById("can-load").textContent = (5 + Math.random() * 18).toFixed(1) + "%";
  document.getElementById("can-err").textContent = String(Sim.errors);
}

function tickCanTraffic() {
  // Continuous simulated bus traffic (mix of OBD-style and J1939)
  const sig = CAN_SIGNALS[Math.floor(Math.random() * CAN_SIGNALS.length)];
  let data;
  if (sig.pid === "05") {
    // OBD coolant: single byte A = temp + 40
    const a = Math.max(0, Math.min(255, Math.round(Sim.temp + 40)));
    data = `03 41 05 ${a.toString(16).padStart(2, "0").toUpperCase()} 00 00 00 00`;
  } else if (sig.pid === "0C") {
    // OBD RPM: ((A*256)+B)/4
    const raw = Math.round(Sim.rpm * 4);
    const a = (raw >> 8) & 0xff, b = raw & 0xff;
    data = `04 41 0C ${a.toString(16).padStart(2, "0").toUpperCase()} ${b.toString(16).padStart(2, "0").toUpperCase()} 00 00 00`;
  } else if (sig.pid === "0D") {
    const a = Math.max(0, Math.min(255, Math.round(Sim.speed)));
    data = `03 41 0D ${a.toString(16).padStart(2, "0").toUpperCase()} 00 00 00 00`;
  } else if (sig.pid === "11") {
    const a = Math.max(0, Math.min(255, Math.round(Sim.throttle * 255 / 100)));
    data = `03 41 11 ${a.toString(16).padStart(2, "0").toUpperCase()} 00 00 00 00`;
  } else if (sig.pid === "2F") {
    const a = Math.max(0, Math.min(255, Math.round(Sim.fuel * 255 / 100)));
    data = `03 41 2F ${a.toString(16).padStart(2, "0").toUpperCase()} 00 00 00 00`;
  } else if (sig.name.includes("Temp") || sig.name.includes("J1939 Temp")) {
    data = ((Sim.temp * 10) & 0xffff).toString(16).padStart(4, "0").toUpperCase() + " 00 00 00 00 00 00";
  } else if (sig.name.includes("RPM") || sig.name.includes("EEC1")) {
    data = (Math.round(Sim.rpm / 0.125) & 0xffff).toString(16).padStart(4, "0").toUpperCase() + " 00 00 FF FF 00 00";
  } else {
    data = randHex(8);
  }
  data = data.replace(/\s+/g, " ").trim();
  if (!data.includes(" ")) data = data.match(/.{1,2}/g).join(" ");
  pushCanFrame(sig.id, data);

  // Signal map with OBD PID labels
  const grid = document.getElementById("signal-grid");
  grid.innerHTML = CAN_SIGNALS.map(s => {
    let val = "—";
    if (s.pid === "05" || s.name.includes("Temp")) val = Sim.temp.toFixed(1);
    else if (s.pid === "0C" || s.name.includes("RPM") || s.name.includes("EEC1")) val = Math.round(Sim.rpm);
    else if (s.pid === "0D" || s.name.includes("Speed")) val = Math.round(Sim.speed);
    else if (s.pid === "11" || s.name.includes("Throttle")) val = Math.round(Sim.throttle);
    else if (s.pid === "2F" || s.name.includes("Fuel")) val = Sim.fuel.toFixed(0);
    else if (s.name.includes("Batt")) val = Sim.batt.toFixed(2);
    const tag = s.pid ? `<span class="pid-tag">OBD ${s.pid}</span>` : "";
    return `<div class="sig-row"><span>${s.id} · ${s.name} ${tag}</span><strong>${val} ${s.unit}</strong></div>`;
  }).join("");
}

// ---------- Logging ----------
function logSys(msg, level = "") {
  const el = document.getElementById("sys-log");
  const time = new Date().toLocaleTimeString("en-GB", { hour12: false });
  const row = document.createElement("div");
  row.innerHTML = `<span class="t">${time}</span><span class="${level}">${msg}</span>`;
  el.prepend(row);
  while (el.children.length > 40) el.removeChild(el.lastChild);
}

// ---------- Tabs ----------
document.querySelectorAll(".tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("view-" + btn.dataset.view).classList.add("active");
  });
});

document.getElementById("btn-send").addEventListener("click", () => {
  const id = "0x" + document.getElementById("gen-id").value.replace(/^0x/i, "").toUpperCase();
  const data = document.getElementById("gen-data").value.trim();
  pushCanFrame(id, data);
  logSys(`TX ${id}  ${data}`, "ok");
});

document.getElementById("btn-burst").addEventListener("click", () => {
  for (let i = 0; i < 10; i++) setTimeout(() => tickCanTraffic(), i * 40);
  logSys("Burst: 10 CAN frames injected", "ok");
});

// ---------- Main loop ----------
function clock() {
  document.getElementById("clock").textContent =
    new Date().toLocaleTimeString("en-GB", { hour12: false });
}

async function tick() {
  await fetchSensors();
  renderGauges();
  updateSideMetrics();
}

logSys("Command Center online", "ok");
logSys("Virtual CAN (vcan0) simulation ready", "ok");
logSys("Trying Sensor API " + API_URL, "ok");

clock();
setInterval(clock, 1000);
tick();
setInterval(tick, 100);
setInterval(tickCanTraffic, 400);
