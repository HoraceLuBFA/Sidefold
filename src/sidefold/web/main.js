const $ = (id) => document.getElementById(id);
const code = location.hash.slice(1);
if (code) {
  sessionStorage.setItem("ff", code);
  history.replaceState(null, "", "/");
}
const secret = sessionStorage.getItem("ff") || "";
const paths = {
  stack: "M3 5h18M3 12h18M3 19h18M7 3v4M14 10v4M10 17v4",
  up: "M12 20V4M5 11l7-7 7 7",
  cross: "M6 6l12 12M6 18L18 6",
  eject: "M3 15l9-11 9 11H3zM3 20h18",
  attach: "M4 15v5h16v-5M12 4v11m-5-5 5 5 5-5",
  arrow: "M9 5l7 7-7 7",
  down: "M5 9l7 7 7-7",
  move: "M3 6h7l2 3h9v10H3z M8 14h8m-3-3 3 3-3 3",
  trash: "M3 6h18 M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7 M14 10v7",
  edit: "M4 20l1-5L16 4q2-2 4 0t0 4L9 19z M14 6l4 4",
  grip: "M9 5v.2 M15 5v.2 M9 12v.2 M15 12v.2 M9 19v.2 M15 19v.2",
  off: "M12 3l8 3v6q0 6-8 9-8-3-8-9V6z",
  eye: "M2 12q10-15 20 0-10 15-20 0z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  reveal: "M10 5H4v15h15v-6 M13 4h7v7 M20 4L10 14",
  compact: "M4 5h16M4 10h16M4 15h16M4 20h16",
  wide: "M4 5h16 M4 12h16 M4 19h16",
  collapse: "M5 3l7 6 7-6 M5 21l7-6 7 6",
  expand: "M5 9l7-6 7 6 M5 15l7 6 7-6",
  offline:
    "M4 4l16 16 M9 5q9-4 13 6 M2 11q1-3 4-4 M5 14q4-5 8-3 M9 17q3-3 6 0 M12 20h.1",
  book: "M5 4h14v17l-7-4-7 4z",
  work: "M3 8h18v12H3z M9 8V4h6v4 M3 13h18 M12 12v3",
  code: "M7 6l-6 6 6 6 M17 6l6 6-6 6 M14 4l-4 16",
  school: "M2 9l10-5 10 5-10 5z M6 12v5q6 5 12 0v-5 M22 9v7",
  star: "M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M9 14l2 2 5-5",

  add: "M12 4v16 M4 12h16",
  folder:
    "M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18",
  all: "M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z",
  server: "M3 4h18v6H3z M3 14h18v6H3z M6 7h.4 M6 17h.4",
  pc: "M3 4h18v13H3z M8 21h8 M12 17v4",
  cloud: "M7 18a5 5 0 1 1 0-10 6 6 0 0 1 11 2 4 4 0 0 1 0 8z",
  search: "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0 M15 15l5 5",
  copy: "M8 8h12v13H8z M4 16V3h11",
  guard: "M12 3l8 3v6q0 6-8 9-8-3-8-9V6z M9 12l2 2 4-5",
  refresh: "M20 11a8 8 0 1 0-2 6 M20 4v7h-7",
  undo: "M9 4L3 10l6 6 M3 10h11q7 0 7 6v3",
  drive: "M3 14l3-9h12l3 9v5H3z M3 14h18 M17 16.5h.1",
};
function icon(k) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("aria-hidden", true);
  let p = document.createElementNS(s.namespaceURI, "path");
  p.setAttribute("d", paths[k]);
  s.append(p);
  return s;
}
function el(tag, css, text) {
  let x = document.createElement(tag);
  if (css) x.className = css;
  if (text !== undefined) x.textContent = text;
  return x;
}
function btn(title, fn) {
  let b = el("button", "", title);
  b.onclick = fn;
  return b;
}
async function api(op, body) {
  let res;
  try {
    res = await fetch("/" + op, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Finder-Key": secret },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(
        op === "choose"
          ? 185000
          : op.startsWith("groups/") || op === "undo"
            ? 180000
            : 18000,
      ),
    });
  } catch {
    throw Error("本机服务没有响应。请稍后刷新，核对访达中的实际路径。");
  }
  const x = await res.json();
  if (!res.ok) throw Error(x.error || "操作失败");
  return x;
}
$("logo").append(icon("star"));
for (const t of ["search", "refresh", "undo", "add"]) $(t).prepend(icon(t));
$("pick").prepend(icon("folder"));
let data = { rows: [] },
  edit = null,
  busy = false,
  seq = 0,
  timer,
  reading = false,
  picking = false,
  drag = null;
let mode = localStorage.view === "device" ? "device" : "group",
  scope = "",
  compact = localStorage.compact === "1",
  folded = new Set(),
  shown = [],
  visible = [],
  openGroups = [];
try {
  folded = new Set(JSON.parse(localStorage.folded || "[]"));
} catch {}
// One initial pass per opened page. Periodic list refreshes only read state.
let autoStarted = false,
  batchRunning = false,
  configuring = false,
  ejectTarget = null;
const jobs = new Map(),
  notes = new Map();
const networks = () => data.volumes || [],
  findVolume = (k) => networks().find((v) => v.key === k);
const volLabel = (v) =>
  v.device === v.volume ? v.volume : v.device + " / " + v.volume;
function requestVolume(v, action, extra = {}) {
  return api("volume", { action, key: v?.key, stamp: v?.stamp, ...extra });
}
function volButton(v, inline = false) {
  const on = v.status === "已挂载",
    inProgress = jobs.get(v.key),
    disabled = v.status === "待核对";
  const title = (on ? "卸载" : "挂载") + " " + volLabel(v);
  const b = btn(inProgress || (disabled ? "核对" : on ? "卸载" : "挂载"), () =>
    on ? askEject(v) : connectOne(v, "mount"),
  );
  b.className = "volumeAction" + (on ? " eject" : "");
  if (!inline && !inProgress && !disabled)
    b.prepend(icon(on ? "eject" : "attach"));
  b.title = disabled
    ? "请在访达中核对共享来源"
    : title + " · 关联 " + v.count + " 条收藏";
  b.setAttribute("aria-label", title);
  b.disabled = !!inProgress || disabled || configuring;
  return b;
}
function drawVolumes() {
  const all = networks(),
    total = all.length,
    up = all.filter((v) => v.status === "已挂载").length;
  const ready = all.filter((v) => v.status === "离线" && v.auto);
  const main = $("mountOpen");
  main.replaceChildren(
    icon("server"),
    document.createTextNode("挂载"),
    el("small", "", up + "/" + total),
  );
  main.disabled = !data.volumes;
  main.title = "管理网络共享，已挂载 " + up + " / " + total;
  if (!$("mountPanel").open) return;
  $("mountAuto").checked = !!data.autoMount;
  $("mountAuto").disabled = configuring;
  $("mountBatch").disabled =
    batchRunning || configuring || !ready.length || jobs.size > 0;
  $("mountBatch").textContent = batchRunning
    ? "正在尝试…"
    : "挂载勾选项" + (ready.length ? " (" + ready.length + ")" : "");
  $("mountSummary").textContent =
    total +
    " 个共享 · 已挂载 " +
    up +
    " 个 · 关联 " +
    all.reduce((sum, v) => sum + v.count, 0) +
    " 条收藏" +
    (jobs.size ? " · " + jobs.size + " 个处理中" : "");
  const list = $("volRows"),
    scroll = list.scrollTop,
    frag = document.createDocumentFragment();
  const head = el("div", "volRow volHead");
  for (const s of ["设备与共享", "状态", "自动", "操作"])
    head.append(el("span", "", s));
  frag.append(head);
  for (const v of all) {
    const row = el("div", "volRow"),
      details = el("div"),
      title = el("div", "row volTitle"),
      label = el("label"),
      c = el("input"),
      status = el(
        "span",
        "state dot" +
          (v.status === "已挂载"
            ? " online"
            : v.status === "待核对"
              ? " check"
              : ""),
        v.status,
      );
    title.append(
      icon(glyph(v.device, v.proto)),
      document.createTextNode(volLabel(v)),
    );
    details.append(
      title,
      el("div", "volSub", v.proto + " · " + v.count + " 条收藏"),
    );
    const note = notes.get(v.key);
    if (!jobs.has(v.key) && note && v.status === note.state)
      details.append(el("div", "volNote", note.text));
    c.type = "checkbox";
    c.checked = v.auto;
    c.disabled = configuring || !!jobs.get(v.key) || v.status === "待核对";
    c.setAttribute("aria-label", "自动挂载 " + volLabel(v));
    c.onchange = () => configure(v, c.checked);
    label.append(c);
    row.append(details, status, label, volButton(v));
    frag.append(row);
  }
  if (!total) frag.append(el("div", "empty", "当前没有可挂载的网络收藏"));
  list.replaceChildren(frag);
  list.scrollTop = scroll;
}
function reportVolume(s) {
  if ($("mountPanel").open) $("mountSummary").textContent = s;
  else toast(s);
}
async function configure(v, enabled) {
  if (configuring) return;
  configuring = true;
  drawVolumes();
  let error = "";
  try {
    await requestVolume(v, v ? "allow" : "global", { enabled });
    if (v) {
      const current = findVolume(v.key);
      if (current) current.auto = enabled;
      notes.delete(v.key);
    } else data.autoMount = enabled;
  } catch (e) {
    error = e.message;
  } finally {
    configuring = false;
    drawVolumes();
    await refresh(true);
    if (error) reportVolume(error);
  }
}
async function connectOne(v, action, extra = {}, bulk = false) {
  const k = v.key;
  if (jobs.has(k)) return;
  const eject = action === "unmount";
  jobs.set(k, eject ? "卸载中" : "挂载中");
  notes.delete(k);
  draw();
  let result;
  try {
    result = await requestVolume(v, action, extra);
  } catch (e) {
    result = { outcome: "failed", message: e.message };
  } finally {
    jobs.delete(k);
  }
  if (result.outcome === "failed" || (result.outcome === "skipped" && !bulk))
    notes.set(k, { state: v.status, text: result.message });
  await refresh(true);
  draw();
  if (!bulk && !eject) reportVolume(volLabel(v) + " · " + result.message);
  return result;
}
async function connectAll(automatic) {
  if (batchRunning) return;
  const todo = networks().filter((v) => v.status === "离线" && v.auto);
  if (!todo.length) return;
  let done = 0,
    failed = 0;
  batchRunning = true;
  drawVolumes();
  try {
    for (const src of todo) {
      if (automatic && !data.autoMount) break;
      const v = findVolume(src.key);
      if (
        !v ||
        src.stamp !== v.stamp ||
        !v.auto ||
        v.status !== "离线" ||
        jobs.has(v.key)
      )
        continue;
      const r = await connectOne(v, automatic ? "auto" : "mount", {}, true);
      if (r?.outcome === "done") done++;
      else if (r?.outcome === "failed") failed++;
    }
  } finally {
    batchRunning = false;
    drawVolumes();
  }
  if ((done || failed || !automatic) && !edit && !$("ejectPanel").open)
    reportVolume(
      "已挂载 " + done + " 个共享 · 跳过 " + (todo.length - done) + " 个",
    );
}
function askEject(v) {
  if (jobs.has(v.key) || edit || $("ejectPanel").open) return;
  ejectTarget = v;
  $("ejectTitle").textContent = "卸载“" + volLabel(v) + "”？";
  $("ejectNote").textContent =
    "这个共享关联 " +
    v.count +
    " 条收藏。卸载后，这些路径将离线，收藏仍会保留。系统会保留正在使用的卷。";
  $("ejectList").replaceChildren(
    ...data.rows
      .filter((r) => r.share === v.key)
      .map((r) => el("div", "", r.path)),
  );
  $("ejectSkip").checked = true;
  $("ejectSkip").disabled = !v.auto;
  $("ejectError").textContent = "";
  $("ejectPanel").showModal();
  $("ejectCancel").focus();
}
$("ejectPanel").oncancel = (e) => {
  if ($("ejectConfirm").disabled) e.preventDefault();
};
$("ejectCancel").onclick = () => $("ejectPanel").close();
$("ejectConfirm").onclick = async () => {
  const v = ejectTarget,
    confirm = $("ejectConfirm"),
    cancel = $("ejectCancel"),
    skip = $("ejectSkip");
  if (!v || confirm.disabled) return;
  confirm.disabled = cancel.disabled = skip.disabled = true;
  confirm.textContent = "卸载中…";
  try {
    const r = await connectOne(v, "unmount", {
      confirm: true,
      pause: skip.checked,
    });
    if (r?.outcome === "done") {
      $("ejectPanel").close();
      reportVolume(volLabel(v) + " · 已卸载");
    } else $("ejectError").textContent = r?.message || "请稍后再试";
  } finally {
    confirm.disabled = cancel.disabled = false;
    skip.disabled = !v.auto;
    confirm.textContent = "确认卸载";
  }
};
$("mountOpen").onclick = () => {
  $("mountPanel").showModal();
  drawVolumes();
};
$("mountClose").onclick = () => $("mountPanel").close();
$("mountAuto").onchange = (e) => configure(null, e.target.checked);
$("mountBatch").onclick = () => connectAll(false);

function folds() {
  localStorage.folded = JSON.stringify([...folded]);
  draw();
}
function toast(s, focus) {
  clearTimeout(timer);
  const t = $("notice");
  t.replaceChildren(document.createTextNode(s));
  if (focus && !shown.includes(focus))
    t.append(
      btn("显示该项", () => {
        scope = "";
        reset();
        jump(focus);
        t.hidden = true;
      }),
    );
  t.hidden = false;
  timer = setTimeout(() => (t.hidden = true), focus ? 5500 : 3500);
}
function tool(k, title, fn, text = "") {
  const b = btn(text, fn);
  b.prepend(icon(k));
  b.title = title;
  b.setAttribute("aria-label", title);
  return b;
}
function glyph(name, proto) {
  if (
    proto === "本机" ||
    data.rows.some((x) => x.proto === "本机" && x.device === name)
  )
    return "pc";
  if (proto === "WebDAV") return "cloud";
  if (proto === "外接卷") return "drive";
  if (
    proto === "SMB" ||
    data.rows.some((x) => x.device === name && x.proto === "SMB")
  )
    return "server";
  return "folder";
}
function jump(key) {
  const r = data.rows.find((x) => x.id === key);
  if (!r) return;
  if (folded.delete(mode + ":" + r[mode])) folds();
  const item = [...document.querySelectorAll(".item")].find(
    (t) => t.dataset.key === key,
  );
  if (item) {
    item.scrollIntoView({ block: "nearest" });
    item.classList.add("changed");
  }
}
function reset() {
  $("filter").selectedIndex = 0;
  $("q").value = "";
  $("list").scrollTop = 0;
  draw();
}
function choose(v, s) {
  mode = v;
  scope = s;
  localStorage.view = v;
  $("list").scrollTop = 0;
  draw();
}
function setOpt(b, on) {
  b.classList.toggle("on", on);
  b.setAttribute("aria-pressed", on);
}
function match(r, f) {
  return (
    !f ||
    f === "全部状态" ||
    f === r.status ||
    (f === "同名" && r.duplicate) ||
    (f === "自动保护" && r.protected) ||
    (f === "已隐藏" && r.hidden) ||
    (f === "未保护的外部收藏" && r.volume && !r.protected)
  );
}
function appendMatch(node, s, words) {
  if (!words.length) {
    node.textContent = s;
    return;
  }
  const parts = words
    .map((w) => w.replace(/[.*+?^$()|[\]\\]/g, "\\$&"))
    .join("|");
  const pattern = new RegExp("(" + parts + ")", "giu");
  s.split(pattern).forEach((p, i) =>
    node.append(i % 2 ? el("mark", "", p) : document.createTextNode(p)),
  );
}
function dragEnd() {
  document
    .querySelectorAll(".dragging,.drop")
    .forEach((x) => x.classList.remove("dragging", "drop"));
  drag = null;
}
function droppable(node, h, before = "") {
  if (!h) return;
  node.ondragover = (e) => {
    if (!drag || drag.id === before) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    document.querySelectorAll(".drop").forEach((t) => {
      if (t !== node) t.classList.remove("drop");
    });
    node.classList.add("drop");
  };
  node.ondragleave = (e) => {
    if (!node.contains(e.relatedTarget)) node.classList.remove("drop");
  };
  node.ondrop = (e) => {
    e.preventDefault();
    const r = drag;
    dragEnd();
    if (r && before !== r.id) openAction("move", r, h.id, before);
  };
}
function headerFor(g) {
  return g === "未分组"
    ? { id: "@loose", pos: 0, group: g }
    : data.rows.find((x) => x.header && x.group === g);
}
function navBuild(items, groups, devices) {
  const nav = $("groups"),
    scroll = nav.scrollTop;
  nav.replaceChildren();
  $("mobile").replaceChildren();
  for (const [v, values] of [
    ["group", groups],
    ["device", devices],
  ]) {
    const kind = v === "group" ? "边栏分组" : "设备来源",
      opt = el("optgroup");
    opt.label = kind;
    for (const [index, name] of ["", ...values].entries()) {
      const count = items.filter((r) => !name || r[v] === name).length,
        active = mode === v && name === scope;
      opt.append(
        new Option(
          name || "全部 · " + kind,
          JSON.stringify([v, name]),
          false,
          active,
        ),
      );
      if (v !== mode) continue;
      if (index === 1) nav.append(el("div", "cat", kind));
      const b = btn("", () => choose(v, name));
      const proto =
        v === "device" ? items.find((r) => r.device === name)?.proto : "";
      b.append(
        icon(name ? glyph(name, proto) : "all"),
        el("span", "", name || "全部收藏"),
        el("small", "", count),
      );
      if (active) {
        b.classList.add("on");
        b.setAttribute("aria-current", "true");
      }
      if (name) {
        b.title = name;
        if (v === "group") droppable(b, headerFor(name));
      }
      nav.append(b);
    }
    $("mobile").append(opt);
  }
  nav.scrollTop = scroll;
  setOpt($("byGroup"), mode === "group");
  setOpt($("byDevice"), mode === "device");
}
function renderItem(r, words) {
  const line = el("div", "grid item"),
    info = el("div", "info"),
    name = el("div", "name"),
    loc = el("div", "path"),
    a = el("div", "actions"),
    grip = el("span", "grip"),
    text = el("div");
  const n = el("span");
  appendMatch(n, r.name, words);
  name.append(n);
  name.title = r.name;
  if (r.duplicate) name.append(el("small", "tag", "同名"));
  const path = r.path || "访达系统入口";
  appendMatch(loc, path, words);
  loc.title = path;
  if (!r.reason && mode === "group") {
    const dots = icon("grip");
    dots.style.strokeWidth = 3.7;
    grip.append(dots);
    grip.title = "拖到分组或另一条收藏前";
    grip.draggable = true;
    grip.ondragstart = (e) => {
      drag = r;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("application/x-favorite", "item");
      line.classList.add("dragging");
    };
    grip.ondragend = dragEnd;
  }
  if (mode === "group") droppable(line, headerFor(r.group), r.id);
  text.style.minWidth = "0";
  text.append(name, loc);
  const folder = icon("folder");
  folder.classList.add("folder");
  info.append(grip, folder, text);
  const source = el("div", "device"),
    first = el("button", "sourceLabel"),
    nm = mode === "group" ? r.device : r.group;
  const other = mode === "group" ? "device" : "group";
  first.title =
    (other === "device" ? "查看设备来源" : "查看边栏分组") + " · " + nm;
  first.setAttribute("aria-label", first.title);
  first.onclick = () => choose(other, nm);
  const txt = el("span");
  appendMatch(txt, nm, words);
  first.append(icon(glyph(nm, mode === "group" ? r.proto : "")), txt);
  source.append(first);
  const subtitle = r.volume
    ? r.proto === "外接卷"
      ? "移动硬盘"
      : r.proto + (r.volume !== nm ? " · " + r.volume : "")
    : mode === "device"
      ? r.device
      : "";
  if (subtitle) {
    const sub = el("span", "sourceSub");
    appendMatch(sub, subtitle, words);
    source.append(sub);
  }
  const st = el("div", "state"),
    state = el(
      "span",
      "dot" +
        (r.status === "已挂载" || r.status === "本机"
          ? " online"
          : r.status === "待核对"
            ? " check"
            : ""),
      r.status,
    );
  st.append(state);
  if (r.share) {
    const v = findVolume(r.share);
    if (v && v.status !== "待核对") st.append(volButton(v, true));
  }
  if (r.hidden) st.append(el("span", "hiddenMark", "已隐藏"));
  if (r.volume)
    st.title =
      r.status === "待核对"
        ? "发现同名卷或挂载信息不足，请核对来源"
        : r.status === "离线"
          ? "原卷未挂载，显示已存书签路径"
          : "挂载点存在，打开时核实目录";
  const prot = el("div", "protection");
  if ((r.volume || r.protected) && !r.reason) {
    const b = tool(
      r.protected ? "guard" : "off",
      (r.protected ? "关闭" : "开启") + "自动保护 · " + r.name,
      () => openAction("protect", r),
    );
    b.className = "toggle";
    setOpt(b, r.protected);
    prot.append(b);
  }
  const label = r.group + " " + r.name;
  if (r.path)
    a.append(
      tool("copy", "复制路径 · " + label, async () => {
        try {
          await navigator.clipboard.writeText(r.path);
          toast("已复制 " + r.name + " 的路径");
        } catch {
          toast("请选中路径后按 ⌘ C 复制");
        }
      }),
    );
  if (
    !data.demo &&
    r.path &&
    !r.path.endsWith(".cannedSearch") &&
    (!r.volume || r.status === "已挂载")
  )
    a.append(
      tool("reveal", "在访达中显示 · " + label, async () => {
        try {
          await api("reveal", { id: r.id, version: r.version });
        } catch (e) {
          toast(e.message);
        }
      }),
    );
  if (!r.reason) {
    for (const [op, k, title] of [
      ["move", "move", "移动"],
      ["save", "edit", "编辑"],
    ]) {
      const b = tool(k, title + " " + label, () => openAction(op, r));
      b.firstChild.classList.add("narrowIcon");
      b.append(el("span", "actionText", title));
      if (op === "save") b.classList.add("editBtn");
      a.append(b);
    }
    const del = tool("trash", "移除 " + label, () => openAction("remove", r));
    del.className = "remove";
    a.append(del);
  } else {
    const ro = el("span", "readonly", "只读");
    ro.title = r.reason;
    a.append(ro);
  }
  line.dataset.key = r.id;
  line.append(info, source, st, prot, a);
  return line;
}
function draw() {
  const items = data.rows.filter((x) => !x.header),
    gs = [...new Set(data.rows.map((x) => x.group))],
    devices = [...new Set(items.map((x) => x.device))];
  const keys = mode === "group" ? gs : devices;
  if (!keys.includes(scope)) scope = "";
  navBuild(items, gs, devices);
  const words = [
    ...new Set(
      $("q")
        .value.trim()
        .normalize()
        .toLowerCase()
        .split(/\s+/)
        .filter(Boolean),
    ),
  ];
  const f = $("filter").value,
    base = items.filter((r) => !scope || r[mode] === scope);
  const pool = base.filter((r) => {
    const s = [r.name, r.group, r.path, r.volume, r.device, r.proto]
      .join(" ")
      .toLowerCase()
      .normalize();
    return words.every((w) => s.includes(w));
  });
  const stats = $("stats");
  stats.replaceChildren();
  for (const [val, k] of [
    ["", "all"],
    ["同名", "copy"],
    ["离线", "offline"],
    ["自动保护", "guard"],
    ["已隐藏", "eye"],
  ]) {
    const b = tool(
      k,
      val || "全部",
      () => {
        $("filter").value = val || "全部状态";
        $("list").scrollTop = 0;
        draw();
      },
      val || "全部",
    );
    b.append(el("small", "", pool.filter((x) => match(x, val)).length));
    setOpt(b, val ? val === f : f === "全部状态");
    stats.append(b);
  }
  if (words.length || f !== "全部状态") {
    const b = btn("清除筛选", reset);
    b.id = "clear";
    stats.append(b);
  }
  visible = pool.filter((x) => match(x, f));
  const filtered = words.length > 0 || f !== "全部状态";
  $("app").classList.toggle("compact", compact);
  $("heading").textContent =
    scope || (mode === "group" ? "全部收藏" : "按设备查看");
  $("num").textContent = visible.length + " 项";
  $("sourceHead").textContent = mode === "group" ? "设备来源" : "边栏分组";
  $("summary").textContent =
    items.length +
    " 条收藏 · " +
    (data.groups?.items.length || 0) +
    " 个分组 · " +
    items.filter((x) => x.protected).length +
    " 条自动保护 · " +
    items.filter((x) => x.hidden).length +
    " 条隐藏";
  $("service").replaceChildren(
    icon("guard"),
    document.createTextNode(
      data.agent === true
        ? "自动显示已启用"
        : data.agent === false
          ? "自动显示已暂停"
          : "保护服务待核对",
    ),
  );
  $("service").classList.toggle("off", !data.agent);
  $("tip").textContent =
    mode === "group"
      ? "拖动手柄调整顺序或移入左侧分组"
      : "按设备聚合，原边栏顺序保持不变";
  $("undo").disabled = !data.undo || busy;
  $("add").disabled = busy || !data.groups || data.groups.pending;
  updateStudioAccess();
  $("density").replaceChildren(
    icon(compact ? "wide" : "compact"),
    document.createTextNode(compact ? "完整" : "紧凑"),
  );
  $("density").title = compact ? "显示完整路径" : "压缩长路径和行距";
  const frag = document.createDocumentFragment();
  shown = [];
  openGroups = [];
  for (const key of keys) {
    if (scope && key !== scope) continue;
    const list = visible.filter((x) => x[mode] === key),
      h = mode === "group" && headerFor(key);
    if (!list.length && (!h || filtered)) continue;
    const tag = mode + ":" + key,
      collapsed = !filtered && folded.has(tag);
    openGroups.push(tag);
    const t = el("div", "group"),
      fold = tool(
        collapsed ? "arrow" : "down",
        (collapsed ? "展开" : "收起") + key,
        () => {
          if (folded.has(tag)) folded.delete(tag);
          else folded.add(tag);
          folds();
        },
        key,
      );
    fold.append(el("small", "", list.length));
    fold.className = "fold";
    fold.setAttribute("aria-expanded", String(!collapsed));
    if (filtered) {
      fold.disabled = true;
      fold.title = "筛选结果自动展开";
      fold.style.opacity = "1";
    }
    t.append(fold);
    if (h) {
      droppable(t, h);
      const plus = tool(
        "add",
        "添加到 " + key,
        () => openAction("add", null, h.id),
        "添加",
      );
      plus.className = "plus";
      t.append(plus);
    }
    frag.append(t);
    if (!collapsed)
      for (const r of list) {
        frag.append(renderItem(r, words));
        shown.push(r.id);
      }
  }
  const closed = openGroups.every((k) => folded.has(k));
  $("foldAll").replaceChildren(
    icon(closed ? "expand" : "collapse"),
    document.createTextNode(closed ? "展开" : "折叠"),
  );
  $("foldAll").title = filtered
    ? "请先清除筛选"
    : closed
      ? "展开当前分组"
      : "收起当前分组";
  $("foldAll").disabled = filtered || !openGroups.length;
  if (!openGroups.length) {
    const empty = el(
      "div",
      "empty",
      data.rows.length ? "没有匹配的收藏" : "从新增收藏或分组管理开始",
    );
    empty.append(
      el("br"),
      btn("清除筛选并查看全部", () => {
        scope = "";
        reset();
      }),
    );
    frag.append(empty);
  }
  $("rows").replaceChildren(frag);
  drawVolumes();
}

function connected() {
  $("warn").hidden = true;
  $("live").className = "sync dot";
  $("live").textContent =
    "已同步  " + new Date().toLocaleTimeString("zh-CN", { hour12: false });
}
function accept(d) {
  data = d;
  draw();
  firstSetup();
  if (!autoStarted) {
    autoStarted = true;
    if (d.autoMount) queueMicrotask(() => connectAll(true));
  }
  if (edit && !busy) {
    if (
      edit.layout !== data.layout ||
      (edit.op === "undo" && edit.undoKey !== JSON.stringify(data.undo))
    ) {
      edit.stale = true;
      $("msg").textContent =
        "收藏或顺序已变化。请保留需要的路径，关闭后重新选择。";
      $("save").disabled = true;
    } else edit.rev = d.rev;
  }
}
async function refresh(force = false) {
  if (busy || drag || (reading && !force)) return;
  reading = true;
  const n = ++seq;
  try {
    const d = await api("list", { rev: force ? "" : data.rev });
    if (n !== seq || drag) return;
    if (!d.same) accept(d);
    connected();
  } catch (e) {
    if (n === seq) {
      $("warn").hidden = false;
      $("warn").textContent = e.message;
      $("live").className = "sync dot bad";
      $("live").textContent = "同步暂停";
    }
  } finally {
    if (n === seq || busy) reading = false;
  }
}
function positions(before = "") {
  const groupItem =
    $("destinationGroup").value === "@loose"
      ? headerFor("未分组")
      : data.rows.find((x) => x.id === $("destinationGroup").value);
  const s = $("before");
  s.replaceChildren(new Option("组内末尾", ""));
  if (!groupItem) return;
  for (const x of data.rows.slice(groupItem.pos)) {
    if (x.header) break;
    if (x.id !== edit.id)
      s.add(new Option("放在「" + x.name + "」之前 · " + x.device, x.id));
  }
  s.value = before;
}
$("destinationGroup").onchange = () => positions();
function openAction(op, r = null, preset = "", before = "") {
  const undo = op === "undo",
    a = undo ? data.undo : null;
  const adding = op === "add",
    editing = op === "save",
    restoring = undo && a.op === "remove",
    moving = op === "move",
    protecting = op === "protect";
  const dropping = op === "remove" || (undo && a.op === "add");
  if (undo) r = restoring ? a : data.rows.find((x) => x.id === a.id);
  if ((!adding && !r) || busy || picking || edit) return;
  edit = {
    op,
    id: r?.id,
    version: r?.version,
    rev: data.rev,
    layout: data.layout,
    enabled: !r?.protected,
    undoKey: JSON.stringify(data.undo),
  };
  const wording = {
    add: [
      "新增收藏",
      "添加到访达",
      "选择文件夹或粘贴路径。网络共享和移动硬盘请先挂载，添加后自动加入保护名单。",
    ],
    save: [
      "编辑收藏路径",
      "保存到访达",
      "只更改收藏指向，磁盘上的文件夹保持原位。可按 ⌥⌘C 复制访达中选中的路径。",
    ],
    move: [
      "移动收藏",
      "确认移动",
      "调整访达边栏中的位置。收藏目标和保护设置保持原样。",
    ],
    protect: [
      r?.protected ? "关闭这条收藏的自动保护？" : "开启这条收藏的自动保护？",
      r?.protected ? "关闭保护" : "开启保护",
      r?.protected
        ? "关闭后仍保留这条收藏。以后断开设备时，由访达决定是否隐藏。"
        : data.agent
          ? "访达隐藏这条收藏时，自动显示服务会恢复它。"
          : "本次更新保护名单。可在“设备与显示”中查看全局状态。",
    ],
    remove: [
      "从边栏移除收藏？",
      "从边栏移除",
      "只移除边栏入口，原文件夹和文件均保留。" +
        (r?.volume ? "撤销时请先挂载原磁盘或共享。" : ""),
    ],
  };
  const undoText = undo
    ? {
        remove: [
          "恢复已移除的收藏",
          "恢复收藏",
          "恢复到原分组及之前的保护状态。外部路径请先挂载原磁盘或共享。",
        ],
        add: [
          "撤销新增收藏？",
          "从边栏移除",
          "只移除收藏入口，磁盘内容保持原样。",
        ],
        save: ["撤销路径修改", "确认撤销", "将收藏指向上次保存前的文件夹。"],
        move: [
          "撤销位置调整",
          "确认撤销",
          "恢复到“" + a.originalGroup + "”中的原位置，文件夹保持原位。",
        ],
        protect: [
          "撤销保护设置",
          "确认撤销",
          (a.previous ? "重新开启" : "关闭") + "这条收藏的自动保护。",
        ],
      }[a.op]
    : null;
  const [title, confirm, hint] = undoText || wording[op];
  $("title").textContent = title;
  $("save").textContent = confirm;
  $("hint").textContent = hint;
  $("what").textContent = adding
    ? "收藏会添加到指定组的末尾。"
    : [...new Set([r.name, r.group, r.device, r.volume].filter(Boolean))].join(
        "  /  ",
      );
  $("source").hidden = adding;
  $("sourceTitle").textContent = restoring
    ? "原路径"
    : dropping
      ? "即将移除的收藏路径"
      : "当前路径";
  $("old").textContent = r?.path || "";
  $("destination").hidden = !(adding || moving);
  $("position").hidden = !moving;
  if (adding || moving) {
    const sel = $("destinationGroup");
    sel.replaceChildren(new Option("请选择分组", ""));
    sel.options[0].disabled = true;
    const initial =
      preset ||
      headerFor(moving ? r.group : mode === "group" ? scope : "")?.id ||
      (!data.rows.some((x) => x.header) ? "@loose" : "");
    sel.add(new Option("未分组", "@loose", false, initial === "@loose"));
    for (const h of data.rows.filter((x) => x.header))
      sel.add(new Option(h.group, h.id, false, h.id === initial));
    if (!initial) sel.selectedIndex = 0;
    positions(before);
  }
  $("entry").hidden = !(adding || editing || (undo && a.op === "save"));
  $("pick").hidden = undo;
  $("next").textContent = undo
    ? "恢复到"
    : adding
      ? "文件夹路径"
      : "新文件夹路径";
  $("path").value = adding ? "" : undo ? a.path : r.path;
  $("path").readOnly = undo;
  $("msg").textContent = "";
  $("save").classList.toggle("danger", dropping);
  $("save").disabled = false;
  $("edit").showModal();
  if (dropping || undo || protecting) $("cancel").focus();
  else if (moving || (adding && !$("destinationGroup").value))
    $("destinationGroup").focus();
  else if (!undo) {
    $("path").focus();
    $("path").select();
  }
}
$("pick").onclick = async () => {
  if (!edit || picking || busy) return;
  const previous = edit;
  picking = true;
  $("pick").disabled = true;
  $("save").disabled = true;
  $("msg").textContent = "请在系统窗口中选择文件夹。";
  $("msg").classList.add("prompt");
  $("cancel").disabled = true;
  try {
    const d = await api("choose", {});
    if (previous === edit && !edit.stale) {
      if (d.path) $("path").value = d.path;
      $("msg").textContent = "";
    }
  } catch (e) {
    if (previous === edit) $("msg").textContent = e.message;
  } finally {
    picking = false;
    $("msg").classList.remove("prompt");
    $("cancel").disabled = false;
    $("pick").disabled = false;
    $("save").disabled = Boolean(edit?.stale);
  }
};
$("save").onclick = async () => {
  if (busy || !edit || $("save").disabled) return;
  const { op, id, version, rev, enabled } = edit,
    header = $("destinationGroup").value;
  if ((op === "add" || op === "move") && !header) {
    $("msg").textContent = "请先选择目标分组。";
    $("destinationGroup").focus();
    return;
  }
  if ((op === "add" || op === "save") && !$("path").value.trim()) {
    $("msg").textContent = "请填写文件夹路径。";
    $("path").focus();
    return;
  }
  busy = true;
  seq++;
  reading = false;
  $("msg").textContent = "正在更新…";
  $("save").disabled = true;
  $("cancel").disabled = true;
  let focus = null,
    ok = false;
  try {
    const d = await api(op, {
      id,
      version,
      rev,
      enabled,
      header,
      before: $("before").value,
      path: $("path").value,
    });
    data = d;
    ok = true;
    $("edit").close();
    connected();
    focus = d.focus || (op === "save" || op === "undo" ? id : null);
    if (!d.rows.find((t) => t.id === focus)) focus = null;
  } catch (e) {
    $("msg").textContent = e.message;
  } finally {
    busy = false;
    $("save").disabled = Boolean(edit?.stale);
    $("cancel").disabled = false;
    draw();
    if (ok) {
      if (focus && visible.some((x) => x.id === focus)) jump(focus);
      toast(
        {
          add: "已添加到访达边栏",
          remove: "已从边栏移除，原文件夹已保留",
          save: "已保存收藏路径",
          undo: "已撤销上次修改",
          move: "已更新访达边栏位置",
          protect: enabled ? "已加入保护名单" : "已关闭这条收藏的保护",
        }[op],
        focus,
      );
    }
  }
};
$("edit").oncancel = (e) => {
  if (busy || picking) e.preventDefault();
};
$("edit").onclose = () => (edit = null);
$("cancel").onclick = () => {
  if (!picking) $("edit").close();
};
$("undo").onclick = () =>
  data.undo?.op === "groups" ? undoGroups() : openAction("undo");
$("add").onclick = () => openAction("add");
$("byGroup").onclick = () => choose("group", "");
$("byDevice").onclick = () => choose("device", "");
$("density").onclick = () => {
  compact = !compact;
  localStorage.compact = compact ? "1" : "0";
  draw();
};
$("foldAll").onclick = () => {
  const open = openGroups.every((k) => folded.has(k));
  for (const k of openGroups) {
    if (open) folded.delete(k);
    else folded.add(k);
  }
  folds();
};
$("refresh").onclick = () => refresh(true);
$("mobile").onchange = (e) => choose(...JSON.parse(e.target.value));
for (let k of ["filter", "q"])
  $(k).oninput = () => {
    $("list").scrollTop = 0;
    draw();
  };
document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]")) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("q").focus();
    $("q").select();
  }
  if (e.key === "Escape" && document.activeElement === $("q")) reset();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
});
function start() {
  if (secret) {
    refresh();
    setInterval(() => {
      if (!document.hidden) refresh();
    }, 3000);
  } else {
    $("warn").hidden = false;
    $("warn").textContent = "请重新打开 Sidefold。";
    $("live").textContent = "等待本机授权";
    $("rows").replaceChildren();
  }
}
