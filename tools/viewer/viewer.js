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
const colors = { pressure: "#276496", pulse: "#106a62", setpoint: "#946025", grid: "#d5e1df", cursor: "#455f69" };
const stateLabels = ["关机", "安全", "抽空", "就绪", "运行", "降级", "故障", "维护"];
const stateColors = ["#c8d1d6", "#bbccde", "#a5c9e5", "#afd0c5", "#a1d6c8", "#edc98f", "#f0adaa", "#d9c5e4"];
const scenarios = {"SCN-001": "冷启动", "SCN-002": "剂量控制"};
const chartViews = document.querySelectorAll("[data-chart-view]");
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
let fired = [];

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

function chart(canvas, series, {transform = n => n, format = n => value(n), logarithmic = false} = {}) {
  let minimum = Infinity;
  let maximum = -Infinity;
  for (const line of series) {
    for (const [, sample] of line.points) {
      if (!Number.isFinite(sample) || !Number.isFinite(transform(sample))) continue;
      minimum = Math.min(minimum, transform(sample));
      maximum = Math.max(maximum, transform(sample));
    }
  }
  if (Number.isFinite(minimum) && minimum === maximum) {
    const padding = Math.abs(minimum) * .05 || 1;
    minimum -= padding;
    maximum += padding;
  }
  const first = Math.min(data.time_s[0], data.pulses[0]?.time_s ?? data.time_s[0]);
  const last = Math.max(data.time_s.at(-1), data.pulses.at(-1)?.time_s ?? first);
  const span = last > first ? last - first : 1;
  const margin = {left: 49, right: 13, top: 13, bottom: 23};
  const background = document.createElement("canvas");
  let layout;

  function drawBackground(width, height, ratio) {
    background.width = Math.round(width * ratio);
    background.height = Math.round(height * ratio);
    const ctx = background.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    const {left, top} = margin;
    const right = width - margin.right;
    const bottom = height - margin.bottom;
    const x = (t) => left + (t - first) * (right - left) / span;
    const range = maximum - minimum || 1;
    const axisY = (axisValue) => bottom - (axisValue - minimum) * (bottom - top) / range;
    const y = (sample) => axisY(transform(sample));
    layout = {width, height, ratio, x, y, top, bottom};
    ctx.font = '11px "Segoe UI", sans-serif';
    ctx.fillStyle = "#49646c";
    if (!Number.isFinite(minimum)) {
      ctx.fillText("归档未记录此量", left, top + 16);
      return;
    }
    const gridLines = [];
    if (logarithmic) {
      const interval = range <= 8 ? 1 : Math.ceil(range / 6);
      for (let tick = Math.ceil(minimum / interval) * interval; tick <= maximum; tick += interval) gridLines.push(tick);
    }
    if (gridLines.length < 2) {
      gridLines.length = 0;
      for (let i = 0; i <= 4; i += 1) gridLines.push(minimum + i * range / 4);
    }
    ctx.textAlign = "right";
    for (const tick of gridLines) {
      const row = axisY(tick);
      ctx.fillText(format(tick), left - 6, row + 4);
      ctx.strokeStyle = colors.grid;
      ctx.beginPath();
      ctx.moveTo(left, row);
      ctx.lineTo(right, row);
      ctx.stroke();
    }
    const divisions = width > 420 ? 4 : 2;
    for (let i = 0; i <= divisions; i += 1) {
      const timestamp = first + span * i / divisions;
      ctx.textAlign = i === 0 ? "left" : i === divisions ? "right" : "center";
      const label = Number(timestamp.toFixed(span >= 10 ? 2 : 3));
      ctx.fillText(label + (i === divisions ? " s" : ""), x(timestamp), height - 4);
    }
    for (const line of series) {
      ctx.beginPath();
      ctx.strokeStyle = ctx.fillStyle = line.color;
      ctx.lineWidth = 1.5;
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
  }

  return {
    timeAt(pixel) {
      const width = canvas.clientWidth;
      const plotWidth = Math.max(1, width - margin.left - margin.right);
      return first + Math.max(0, Math.min(1, (pixel - margin.left) / plotWidth)) * span;
    },
    draw(time, marker, markerTime = time) {
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (width < 74 || height === 0) return;
      const dpr = window.devicePixelRatio || 1;
      if (!layout || layout.width !== width || layout.height !== height || layout.ratio !== dpr) drawBackground(width, height, dpr);
      const {x, y, top, bottom} = layout;
      const bitmapWidth = Math.round(width * dpr);
      const bitmapHeight = Math.round(height * dpr);
      if (canvas.width !== bitmapWidth || canvas.height !== bitmapHeight) {
        canvas.width = bitmapWidth;
        canvas.height = bitmapHeight;
      }
      const ctx = canvas.getContext("2d");
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, bitmapWidth, bitmapHeight);
      ctx.drawImage(background, 0, 0);
      if (!Number.isFinite(minimum)) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.strokeStyle = colors.cursor;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(x(time), top);
      ctx.lineTo(x(time), bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      if (Number.isFinite(marker) && Number.isFinite(transform(marker))) {
        ctx.fillStyle = colors.cursor;
        ctx.beginPath();
        ctx.arc(x(markerTime), y(marker), 3.5, 0, 2 * Math.PI);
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
  cursor.setAttribute("aria-valuetext", data.time_s[frame].toFixed(6) + " 秒，第 " + (frame + 1) + " 帧");
  const duration = data.time_s.at(-1) - data.time_s[0];
  const fraction = duration ? (time - data.time_s[0]) / duration : 0;
  byId("state-track").style.setProperty("--position", Math.max(0,Math.min(100,100 * fraction)) + "%");
  byId("pressure").textContent = value(pressure, "Pa");
  byId("pulse-energy").textContent = pulse && pulse.fired === false ? "未发射" : value(pulse?.if_j, "µJ", 1e6);
  pairs(byId("active-state"), [
    ["光源状态", stateLabels[state] ?? data.state_names[state] ?? "—"],
    ["真空就绪", yesNo(channel("VAC_READY"))], ["允许发射激光", yesNo(channel("PERMIT_LASER"))],
  ]);
  pairs(byId("device"), [
    ["主脉冲能量设定", value(channel("MP_ENERGY_SP"), "J")],
    ["中间焦点能量设定", value(channel("E_IF_SETPOINT"), "µJ", 1e6)],
    ["收集镜相对反射率", value(channel("COLL_R_REL"), "%", 100)],
  ]);
  byId("pulse-context").textContent = selectedPulse ? "已定位锡滴" : pulse ? "游标前最近锡滴" : "游标前无锡滴";
  pairs(byId("pulse"), pulse ? [
    ["锡滴编号", pulse.drop],
    [pulse.time_source === "spawn" ? "锡滴生成时刻" : "主脉冲时刻", pulse.time_s.toFixed(9) + " s"],
    ["实际发射", yesNo(pulse.fired)], ["中间焦点能量", value(pulse.if_j, "µJ", 1e6)],
  ] : []);
  plots[0].draw(time, pressure, data.time_s[deviceFrame]);
  plots[1].draw(time, pulse?.fired ? pulse.if_j : null, pulse?.time_s);
  byId("previous").disabled = frame === 0;
  byId("next").disabled = frame === Number(cursor.max);
}

function selectFrame(index) {
  selectedPulse = null;
  pulseRequest += 1;
  pulseStatus.textContent = "";
  byId("pulse-events").hidden = true;
  cursor.value = Math.max(0, Math.min(Number(cursor.max), index));
  transition.value = cursor.value;
  if (transition.selectedIndex < 0) transition.value = "";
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
  transition.value = "";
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
      const labels = {"laser.prepulse": "预脉冲", "laser.mainpulse": "主脉冲"};
      row.textContent = time_ns + " ns · " + (labels[kind] ?? kind);
      return row;
    }));
    panel.hidden = !details.events.length;
  } catch (error) {
    if (sequence === pulseRequest) pulseStatus.textContent = error.message;
  }
}

function chooseChart(view) {
  document.querySelector(".charts").dataset.view = view;
  for (const button of chartViews) button.setAttribute("aria-pressed", String(button.dataset.chartView === view));
}

function buildTimeline() {
  const states = data.channels.SOURCE_STATE ?? [];
  const times = data.time_s;
  const track = byId("state-track");
  const edges = [];
  for (let i = 0; i < states.length; i += 1) {
    if (i === 0 || states[i] !== states[i - 1]) edges.push(i);
  }
  const stateEvents = document.createElement("optgroup");
  stateEvents.label = "光源状态";
  const segments = edges.map((frame, index) => {
    const state = states[frame];
    const text = times[frame].toFixed(2) + " s · " + (stateLabels[state] ?? "无记录");
    if (state != null) stateEvents.append(new Option(text, frame));
    const end = times[edges[index + 1]] ?? times.at(-1);
    const button = document.createElement("button");
    button.type = "button";
    button.title = text;
    button.setAttribute("aria-label", "定位到 " + text);
    button.style.backgroundColor = stateColors[state] ?? "#a8b4b9";
    button.style.flexGrow = Math.max(end - times[frame], data.sample_period_s ?? 0.01);
    if (end - times[frame] >= (times.at(-1) - times[0]) * .13) button.textContent = stateLabels[state] ?? "—";
    button.onclick = () => { stop(); selectFrame(frame); };
    return button;
  });
  track.replaceChildren(...segments);
  track.hidden = !segments.length;
  transition.replaceChildren(new Option("选择关键时刻", ""));
  if (stateEvents.childElementCount) transition.append(stateEvents);
  const energy = data.channels.E_IF_SETPOINT ?? [];
  const energyEvents = document.createElement("optgroup");
  energyEvents.label = "中间焦点能量设定";
  for (let i = 1; i < energy.length; i += 1) {
    if (energy[i] != null && energy[i] !== energy[i - 1]) {
      energyEvents.append(new Option(times[i].toFixed(2) + " s · " + value(energy[i], "µJ", 1e6), i));
    }
  }
  if (energyEvents.childElementCount) transition.append(energyEvents);
  transition.disabled = transition.options.length <= 1;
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
    fired = data.pulses.filter((pulse) => pulse.fired && Number.isFinite(pulse.if_j));
    cursor.max = data.time_s.length - 1;
    drop.value = "";
    buildTimeline();
    chooseChart(data.scenario === "SCN-002" ? "energy" : "pressure");
    pairs(byId("balance"), Object.entries(data.energy_j).map(([key, amount]) => [
      energyLabels[key] ?? key, value(amount, "J"),
    ]));
    const slowPoints = (key) => data.time_s.map((t, i) => [t, data.channels[key]?.[i]]);
    plots = [
      chart(byId("pressure-chart"), [{points: slowPoints("PRESSURE_ZONES"), color: colors.pressure}],
        {transform: Math.log10, format: n => (10 ** n).toPrecision(2).replace(/\.0(?=e|$)/, ""), logarithmic: true}),
      chart(byId("energy-chart"), [
        {points: fired.map((pulse) => [pulse.time_s, pulse.if_j]), color: colors.pulse, dots: true},
        {points: slowPoints("E_IF_SETPOINT"), color: colors.setpoint},
      ], {transform: n => n * 1e6, format: n => n.toFixed(0)}),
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
  const time = plots[1].timeAt(event.offsetX);
  if (fired.length && fired[0].time_s <= time && time <= fired.at(-1).time_s) {
    selectPulse(fired[nearest(fired, time, (pulse) => pulse.time_s)]);
  } else {
    stop();
    selectFrame(nearest(data.time_s, time, (t) => t));
  }
});
for (const button of chartViews) {
  button.onclick = () => { chooseChart(button.dataset.chartView); render(); };
}
const narrow = matchMedia("(max-width: 820px)");
const showDeviceDetails = () => { byId("device-panel").open = !narrow.matches; };
narrow.addEventListener("change", showDeviceDetails);
showDeviceDetails();
new ResizeObserver(() => { if (!dashboard.hidden) render(); }).observe(dashboard);

load("/api/runs").then((runs) => {
  runs.forEach((run, i) => {
    const scenario = [run.scenario, scenarios[run.scenario]].filter(Boolean).join(" ");
    archive.add(new Option([scenario, run.name].filter(Boolean).join(" · "), i));
  });
  archive.disabled = runs.length <= 1;
  return selectArchive();
}).catch((error) => { status.textContent = error.message; });
