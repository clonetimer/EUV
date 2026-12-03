"use strict";

const byId = (id) => document.getElementById(id);
const archive = byId("archive");
const dashboard = byId("dashboard");
const cursor = byId("cursor");
const transition = byId("transition");
const play = byId("play");
const drop = byId("drop");
const status = byId("status");
const pulseStatus = byId("pulse-status");
const colors = { pressure: "#8fbafb", pulse: "#77e2cf", setpoint: "#ffc980", grid: "#385168" };
const stateLabels = ["关机", "安全", "抽空", "就绪", "运行", "降级", "故障", "维护"];
const energyLabels = {
  laser_on_target_J: "打靶激光", euv_inband_J: "带内 EUV", euv_outband_J: "带外 EUV",
  kinetic_J: "碎屑动能", backreflected_J: "反射能量", transmitted_J: "透射能量", residual_heat_J: "剩余热量",
};
let data;
let request = 0;
let pulseRequest = 0;
let selectedPulse = null;
let timer;
let plots = [];

async function load(url) {
  const response = await fetch(url);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function value(v, unit = "", scale = 1) {
  return Number.isFinite(v) ? Number((v * scale).toPrecision(7)).toString() + (unit ? " " + unit : "") : "—";
}

function pairs(list, rows) {
  list.replaceChildren(...rows.map(([label, content]) => {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    definition.textContent = content;
    row.append(term, definition);
    return row;
  }));
}

function atOrBefore(series, time, getTime) {
  let left = 0;
  let right = series.length;
  while (left < right) {
    const middle = Math.floor((left + right) / 2);
    if (getTime(series[middle]) <= time) left = middle + 1;
    else right = middle;
  }
  return left - 1;
}

function nearest(series, time, getTime) {
  const left = atOrBefore(series, time, getTime);
  if (left < 0) return 0;
  if (left === series.length - 1) return left;
  return time - getTime(series[left]) <= getTime(series[left + 1]) - time ? left : left + 1;
}

function chart(canvas, series, transform = (n) => n, format = (n) => value(n)) {
  let minimum = Infinity;
  let maximum = -Infinity;
  for (const line of series) {
    for (const [time, sample] of line.points) {
      if (!Number.isFinite(sample) || !Number.isFinite(transform(sample))) continue;
      minimum = Math.min(minimum, transform(sample));
      maximum = Math.max(maximum, transform(sample));
    }
  }
  const first = Math.min(data.time_s[0], data.pulses[0]?.time_s ?? data.time_s[0]);
  const last = Math.max(data.time_s.at(-1), data.pulses.at(-1)?.time_s ?? first);
  const span = last > first ? last - first : 1;
  return {
    canvas,
    timeAt(pixel) {
      const width = canvas.clientWidth;
      return first + Math.max(0, Math.min(1, (pixel - 58) / Math.max(1, width - 72))) * span;
    },
    draw(time, marker) {
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (width < 74 || height === 0) return;
      const dpr = window.devicePixelRatio || 1;
      const bitmapWidth = Math.round(width * dpr);
      const bitmapHeight = Math.round(height * dpr);
      if (canvas.width !== bitmapWidth || canvas.height !== bitmapHeight) {
        canvas.width = bitmapWidth;
        canvas.height = bitmapHeight;
      }
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const left = 58;
      const right = width - 14;
      const top = 13;
      const bottom = height - 23;
      const x = (t) => left + (t - first) * (right - left) / span;
      const range = maximum - minimum || 1;
      const y = (n) => bottom - (transform(n) - minimum) * (bottom - top) / range;
      ctx.font = "11px system-ui";
      ctx.fillStyle = "#b8cbdc";
      if (!Number.isFinite(minimum)) {
        ctx.fillText("归档未记录此量", left, top + 16);
        return;
      }
      ctx.textAlign = "right";
      for (let i = 0; i <= 4; i += 1) {
        const row = bottom - i * (bottom - top) / 4;
        ctx.fillText(format(minimum + i * range / 4), left - 7, row + 4);
        ctx.strokeStyle = colors.grid;
        ctx.beginPath();
        ctx.moveTo(left, row);
        ctx.lineTo(right, row);
        ctx.stroke();
      }
      ctx.textAlign = "left";
      ctx.fillText(first.toFixed(2) + " s", left, height - 4);
      ctx.textAlign = "right";
      ctx.fillText(last.toFixed(2) + " s", right, height - 4);
      for (const line of series) {
        ctx.beginPath();
        ctx.strokeStyle = ctx.fillStyle = line.color;
        ctx.lineWidth = 1.4;
        let drawing = false;
        for (const [t, sample] of line.points) {
          if (!Number.isFinite(sample) || !Number.isFinite(transform(sample))) {
            drawing = false;
            continue;
          }
          if (line.dots) ctx.fillRect(x(t) - 1, y(sample) - 1, 2, 2);
          else if (drawing) ctx.lineTo(x(t), y(sample));
          else ctx.moveTo(x(t), y(sample));
          drawing = true;
        }
        if (!line.dots) ctx.stroke();
      }
      ctx.strokeStyle = "#e8f3ff";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(x(time), top);
      ctx.lineTo(x(time), bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      if (Number.isFinite(marker) && Number.isFinite(transform(marker))) {
        ctx.fillStyle = "#e8f3ff";
        ctx.beginPath();
        ctx.arc(x(time), y(marker), 4, 0, 2 * Math.PI);
        ctx.fill();
      }
    },
  };
}

function render() {
  if (!data) return;
  const frame = Number(cursor.value);
  const time = selectedPulse?.time_s ?? data.time_s[frame];
  const deviceFrame = selectedPulse ? atOrBefore(data.time_s, time, (t) => t) : frame;
  const channel = (name) => data.channels[name]?.[deviceFrame];
  const pulseIndex = atOrBefore(data.pulses, time, (pulse) => pulse.time_s);
  const pulse = selectedPulse ?? data.pulses[pulseIndex];
  const state = channel("SOURCE_STATE");
  const pressure = channel("PRESSURE_ZONES");
  const yesNo = (flag) => flag == null ? "—" : flag ? "是" : "否";
  const slowTime = deviceFrame < 0 ? "尚无慢采样" : "慢采样 " + data.time_s[deviceFrame].toFixed(2) + " s";
  byId("clock").textContent = selectedPulse
    ? time.toFixed(9) + " s · 锡滴 " + selectedPulse.drop + " · " + slowTime
    : time.toFixed(6) + " s · 第 " + (frame + 1) + " / " + data.time_s.length + " 帧";
  byId("pressure").textContent = value(pressure, "Pa");
  byId("pulse-energy").textContent = value(pulse?.if_j, "µJ", 1e6);
  pairs(byId("device"), [
    ["光源状态", stateLabels[state] ?? data.state_names[state] ?? "—"],
    ["真空就绪", yesNo(channel("VAC_READY"))], ["允许发射激光", yesNo(channel("PERMIT_LASER"))],
    ["主脉冲能量设定", value(channel("MP_ENERGY_SP"), "J")],
    ["中间焦点能量设定", value(channel("E_IF_SETPOINT"), "µJ", 1e6)],
    ["收集镜相对反射率", value(channel("COLL_R_REL"), "%", 100)],
  ]);
  pairs(byId("pulse"), pulse ? [
    ["锡滴编号", pulse.drop], ["主脉冲时刻", pulse.time_s.toFixed(9) + " s"],
    ["实际发射", yesNo(pulse.fired)], ["中间焦点能量", value(pulse.if_j, "µJ", 1e6)],
  ] : []);
  plots[0].draw(time, selectedPulse ? null : pressure);
  plots[1].draw(time, selectedPulse ? pulse?.if_j : null);
  byId("previous").disabled = frame === 0;
  byId("next").disabled = frame === Number(cursor.max);
}

function selectFrame(index) {
  selectedPulse = null;
  pulseRequest += 1;
  pulseStatus.textContent = "";
  byId("pulse-events").hidden = true;
  cursor.value = Math.max(0, Math.min(Number(cursor.max), index));
  render();
}

function stop() {
  clearInterval(timer);
  timer = null;
  play.textContent = "播放";
}

async function selectPulse(pulse) {
  stop();
  selectedPulse = pulse;
  const sequence = ++pulseRequest;
  const frame = atOrBefore(data.time_s, pulse.time_s, (t) => t);
  cursor.value = Math.max(0, frame);
  drop.value = pulse.drop;
  pulseStatus.textContent = "";
  const panel = byId("pulse-events");
  panel.hidden = true;
  render();
  try {
    const details = await load("/api/runs/" + archive.value + "/pulses/" + pulse.drop);
    if (sequence !== pulseRequest) return;
    byId("events").replaceChildren(...details.events.map(({ time_ns, kind }) => {
      const row = document.createElement("li");
      const labels = {"laser.prepulse": "预脉冲", "laser.main": "主脉冲"};
      row.textContent = time_ns + " ns · " + (labels[kind] ?? kind);
      return row;
    }));
    panel.hidden = !details.events.length;
  } catch (error) {
    if (sequence === pulseRequest) pulseStatus.textContent = error.message;
  }
}

async function selectArchive() {
  stop();
  pulseRequest += 1;
  const sequence = ++request;
  dashboard.hidden = true;
  status.hidden = false;
  status.textContent = "正在读取本地归档…";
  try {
    const loaded = await load("/api/runs/" + archive.value);
    if (sequence !== request) return;
    data = loaded;
    cursor.max = data.time_s.length - 1;
    drop.value = "";
    const states = data.channels.SOURCE_STATE ?? [];
    transition.replaceChildren(new Option("选择状态", ""));
    states.forEach((state, i) => {
      if (state == null || (i > 0 && state === states[i - 1])) return;
      transition.add(new Option(data.time_s[i].toFixed(2) + " s · " + (stateLabels[state] ?? state), i));
    });
    pairs(byId("balance"), Object.entries(data.energy_j).map(([key, amount]) => [
      energyLabels[key] ?? key, value(amount, "J"),
    ]));
    const slowPoints = (key) => data.time_s.map((t, i) => [t, data.channels[key]?.[i]]);
    plots = [
      chart(byId("pressure-chart"), [{points: slowPoints("PRESSURE_ZONES"), color: colors.pressure}],
        Math.log10, (n) => "10^" + n.toFixed(1)),
      chart(byId("energy-chart"), [
        {points: data.pulses.map((pulse) => [pulse.time_s, pulse.if_j]), color: colors.pulse, dots: true},
        {points: slowPoints("E_IF_SETPOINT"), color: colors.setpoint},
      ], (n) => n * 1e6, (n) => n.toFixed(0)),
    ];
    dashboard.hidden = false;
    status.hidden = true;
    selectFrame(0);
  } catch (error) {
    if (sequence === request) status.textContent = error.message;
  }
}

archive.addEventListener("change", selectArchive);
cursor.addEventListener("input", () => { stop(); selectFrame(Number(cursor.value)); });
byId("previous").addEventListener("click", () => { stop(); selectFrame(Number(cursor.value) - 1); });
byId("next").addEventListener("click", () => { stop(); selectFrame(Number(cursor.value) + 1); });
play.addEventListener("click", () => {
  if (timer) { stop(); return; }
  if (Number(cursor.value) === Number(cursor.max)) selectFrame(0);
  play.textContent = "暂停";
  timer = setInterval(() => {
    const next = Number(cursor.value) + 1;
    if (next >= Number(cursor.max)) stop();
    selectFrame(next);
  }, Math.max(35, (data.sample_period_s ?? 0.1) * 1000));
});
transition.addEventListener("change", () => {
  if (transition.value !== "") { stop(); selectFrame(Number(transition.value)); }
});
byId("drop-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const pulse = data.pulses.find((item) => item.drop === Number(drop.value));
  if (pulse) selectPulse(pulse);
  else pulseStatus.textContent = "归档中没有这个锡滴编号。";
});
byId("pressure-chart").addEventListener("click", (event) => {
  stop();
  selectFrame(nearest(data.time_s, plots[0].timeAt(event.offsetX), (t) => t));
});
byId("energy-chart").addEventListener("click", (event) => {
  if (data.pulses.length) {
    const i = nearest(data.pulses, plots[1].timeAt(event.offsetX), (pulse) => pulse.time_s);
    selectPulse(data.pulses[i]);
  }
});
new ResizeObserver(() => { if (!dashboard.hidden) render(); }).observe(dashboard);

load("/api/runs").then((runs) => {
  runs.forEach((run, i) => archive.add(new Option([run.scenario, run.name].filter(Boolean).join(" · "), i)));
  return selectArchive();
}).catch((error) => { status.textContent = error.message; });
