const $ = (id) => document.getElementById(id);

const ui = {
  pill: $("link-pill"),
  subtitle: $("subtitle"),
  state: $("state-text"),
  chips: $("chips"),
  fault: $("fault"),
  on: $("btn-on"),
  off: $("btn-off"),
  second: $("second"),
  flame: $("flame"),
  flameVal: $("flame-val"),
  flameHint: $("flame-hint"),
  wave: $("wave"),
  interval: $("interval"),
  intervalVal: $("interval-val"),
  reset: $("btn-reset"),
  meta: $("meta"),
  confirm: $("confirm"),
  toast: $("toast"),
};

let last = null;
let busy = false;
let pendingFlame = null;
let flameTimer = null;

function toast(msg, ok = false) {
  ui.toast.hidden = false;
  ui.toast.textContent = msg;
  ui.toast.className = ok ? "ok" : "";
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { ui.toast.hidden = true; }, 3500);
}

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || res.statusText);
  return body;
}

function chip(text, warn = false) {
  const s = document.createElement("span");
  s.className = warn ? "chip warn" : "chip";
  s.textContent = text;
  return s;
}

function apply(data) {
  last = data;
  const st = data.status || {};
  ui.pill.textContent = data.connected ? "Online" : "Offline";
  ui.pill.className = "pill " + (data.connected ? "ok" : "bad");

  if (!data.connected) {
    ui.state.textContent = "Unreachable";
    ui.subtitle.textContent = data.error || "No Modbus reply";
    return;
  }

  if (st.rf_lost) {
    ui.state.textContent = "Radio lost";
    ui.subtitle.textContent = "Gateway is up; it cannot hear the fireplace. Power-cycle the Ethernet box only.";
    ui.fault.classList.remove("hidden");
    ui.fault.textContent = data.error || "No RF response from the receiver";
    return;
  }

  ui.subtitle.textContent = "DRU / Honeywell";
  if (st.fault) ui.state.textContent = "Fault";
  else if (st.main_on) ui.state.textContent = "On";
  else if (st.pilot_on) ui.state.textContent = "Pilot";
  else ui.state.textContent = "Off";

  ui.chips.replaceChildren();
  if (st.second_on) ui.chips.append(chip("2nd burner"));
  if (st.wave_on) ui.chips.append(chip("Wave"));
  if (st.low_battery) ui.chips.append(chip("Remote battery", true));
  if (st.phase_fault) ui.chips.append(chip("230 V fault", true));
  if (st.ignition_blocked) ui.chips.append(chip("Ignition blocked"));
  if (st.flame_locked) ui.chips.append(chip("Flame locked"));
  if (data.room_temp_c != null) ui.chips.append(chip(`${data.room_temp_c.toFixed(1)} °C`));

  if (st.fault && data.fault_code) {
    ui.fault.classList.remove("hidden");
    ui.fault.textContent = `Fault F${String(data.fault_code).padStart(2, "0")}`;
  } else {
    ui.fault.classList.add("hidden");
  }

  ui.second.checked = !!st.second_on;
  ui.wave.checked = !!st.wave_on;
  ui.flame.disabled = !st.main_on || st.flame_locked || st.wave_on;
  ui.flameHint.textContent = st.wave_on
    ? "Wave is driving the flame pattern."
    : st.main_on
      ? (st.flame_locked ? "Height locked just after ignition." : "Drag, then release to apply.")
      : "Main burner must be on.";

  if (data.wave_interval_s != null && document.activeElement !== ui.interval) {
    ui.interval.value = data.wave_interval_s;
    ui.intervalVal.textContent = `${data.wave_interval_s} s`;
  }
  document.querySelectorAll(".chip-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.preset === data.wave_preset);
  });

  ui.reset.classList.toggle("hidden", !st.reset_allowed);
  const rssi = [];
  if (data.rssi_dfgt_dbm != null) rssi.push(`RF ${data.rssi_dfgt_dbm.toFixed(0)} dBm`);
  ui.meta.textContent = rssi.join(" · ");
}

async function refresh() {
  try {
    apply(await api("/api/status"));
  } catch (err) {
    ui.pill.textContent = "Error";
    ui.pill.className = "pill bad";
    ui.state.textContent = err.message;
  }
}

async function confirmIgnite() {
  ui.confirm.showModal();
  return new Promise((resolve) => {
    ui.confirm.addEventListener("close", () => resolve(ui.confirm.returnValue === "ok"), { once: true });
  });
}

async function run(fn) {
  if (busy) return;
  busy = true;
  try {
    await fn();
    toast("Done", true);
    await refresh();
  } catch (err) {
    toast(err.message);
  } finally {
    busy = false;
  }
}

ui.on.addEventListener("click", () => run(async () => {
  if (!(await confirmIgnite())) throw new Error("Cancelled");
  await api("/api/on", { method: "POST", body: JSON.stringify({ confirm: true }) });
}));

ui.off.addEventListener("click", () => run(() => api("/api/off", { method: "POST" })));

ui.second.addEventListener("change", () => run(async () => {
  const on = ui.second.checked;
  if (on && !(await confirmIgnite())) {
    ui.second.checked = false;
    throw new Error("Cancelled");
  }
  await api("/api/second", { method: "POST", body: JSON.stringify({ on, confirm: on }) });
}));

ui.wave.addEventListener("change", () => run(() =>
  api("/api/wave", { method: "POST", body: JSON.stringify({ enabled: ui.wave.checked }) })
));

ui.flame.addEventListener("input", () => {
  ui.flameVal.textContent = `${ui.flame.value}%`;
});
ui.flame.addEventListener("change", () => {
  pendingFlame = Number(ui.flame.value);
  clearTimeout(flameTimer);
  flameTimer = setTimeout(() => run(() =>
    api("/api/flame", { method: "POST", body: JSON.stringify({ percent: pendingFlame }) })
  ), 150);
});

ui.interval.addEventListener("input", () => {
  ui.intervalVal.textContent = `${ui.interval.value} s`;
});

document.querySelectorAll(".chip-btn").forEach((btn) => {
  btn.addEventListener("click", () => run(() =>
    api("/api/pattern", {
      method: "POST",
      body: JSON.stringify({
        preset: btn.dataset.preset,
        interval_s: Number(ui.interval.value),
      }),
    })
  ));
});

ui.reset.addEventListener("click", () => run(async () => {
  if (!window.confirm("Reset the fireplace lockout?")) throw new Error("Cancelled");
  await api("/api/reset", { method: "POST", body: JSON.stringify({ confirm: true }) });
}));

refresh();
setInterval(refresh, 8000);
