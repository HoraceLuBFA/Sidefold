// The studio owns its draft until the user reviews and confirms a server plan.
const loose = "@loose";
let draft = null,
  reviewed = null,
  panelBusy = false,
  studioMode = "draft",
  didSetup = false,
  dragKey = null;
const studio = $("studio");
for (const id of ["groupBtn", "groupsCompact"]) {
  $(id).onclick = () => openStudio();
  $(id).prepend(icon("all"));
}
for (const id of ["prefsBtn", "prefsCompact"]) {
  $(id).onclick = () => openPrefs();
  $(id).prepend(icon("stack"));
}
$("addGroup").prepend(icon("add"));
function firstSetup() {
  if (!didSetup && data.groups) {
    didSetup = true;
    if (!data.groups.ready || data.groups.pending) openStudio();
  }
}
function updateStudioAccess() {
  const g = data.groups;
  for (const id of ["groupBtn", "groupsCompact", "prefsBtn", "prefsCompact"])
    $(id).disabled = !g || busy;
  const n = $("groupBanner");
  n.replaceChildren();
  n.hidden = true;
  if (!g) return;
  const alert = g.pending
    ? "上次分组操作需要恢复"
    : g.issues.length
      ? g.issues[0].reason
      : !g.ready
        ? "选择分隔符目录和样式，开始整理收藏。"
        : data.demo
          ? "演示模式 · 示例收藏与实际访达分开保存。"
          : "";
  if (alert) {
    n.hidden = false;
    n.append(
      document.createTextNode(alert),
      btn("分组管理", () => openStudio()),
    );
  }
  if (!studio.open || !draft || panelBusy) return;
  $("finishTitles").hidden = true;
  if (g.pending && studioMode === "apply") {
    $("studioApply").disabled = true;
    message("请暂停拖排，关闭窗口后重新打开分组管理，核对恢复记录。");
    return;
  }
  if (draft.token === g.token) {
    if (draft.checkingOrder)
      message("访达已回到原顺序，请返回编辑后重新检查。");
    return;
  }
  if (["apply", "recover"].includes(studioMode)) $("studioApply").disabled = true;
  if (studioMode !== "apply" || !draft.expected) {
    message("访达已变化，请关闭后重新载入分组。");
    return;
  }
  draft.checkingOrder = true;
  const expected = draft.expected;
  const byId = new Map(expected.map((r) => [r.id, r]));
  const present = new Set(data.rows.map((r) => r.id));
  const missing = expected.find((r) => !present.has(r.id));
  if (missing) {
    const readded = missing.path && data.rows.some(
      (r) => !byId.has(r.id) && r.path === missing.path,
    );
    message(
      "请暂停拖排。原收藏“" +
        missing.name +
        (readded
          ? "”的原路径已有新标识。请核对来源后重新预览，避免重复添加。"
          : "”已离开列表。确认误移除后，在访达选中原目录，选择“文件”中的“添加到边栏”，再重新预览。") +
        (missing.path ? " 原路径为 " + missing.path : ""),
    );
    return;
  }
  if (
    g.issues.length ||
    data.rows.length !== expected.length ||
    data.rows.some((row) => {
      const old = byId.get(row.id);
      return (
        !old ||
        row.version !== old.version ||
        row.hidden !== old.hidden ||
        row.reason !== old.reason ||
        row.header !== old.header
      );
    })
  ) {
    message("收藏内容或显示状态已变化，请关闭窗口重新核对。");
    return;
  }
  if (draft.finishing) {
    message("标题确认期间边栏已变化，请关闭窗口重新核对。");
    return;
  }
  if (draft.assisted && draft.assisted.token === g.token) {
    $("finishTitles").hidden = false;
    message("普通收藏已按目标顺序排列。请检查标题位置，再确认只移动标题。");
    return;
  }
  message(
    data.rows.every((row, i) => row.id === expected[i].id)
      ? "已核对访达，标题、收藏顺序和书签版本与预览一致。可以关闭窗口。"
      : "访达顺序正在变化。请按预览继续拖排，或关闭窗口重新载入。",
  );
}
function message(text = "") {
  $("studioMsg").textContent = text;
}
function flipBusy(on) {
  panelBusy = on;
  for (const x of [
    "closeStudio",
    "finishTitles",
    "studioBack",
    "studioApply",
    "saveTemplate",
    "loadTemplate",
  ])
    $(x).disabled = on;
  $("studioBody").inert = on;
}
function newItem(name = "") {
  return { key: "@" + crypto.randomUUID(), name, count: 0 };
}
function openStudio() {
  if (busy || !data.groups || studio.open) return;
  const g = data.groups,
    first = !g.ready;
  draft = {
    token: g.token,
    items: g.items.map((x) => ({ ...x })),
    original: g,
    rows: data.rows,
    favorites: data.rows.filter((r) => !r.header),
    starts: new Map(),
    loose,
    routes: {},
  };
  if (first && !draft.items.length) {
    draft.items = [newItem("常用"), newItem("项目"), newItem("网络共享")];
    if (g.loose) draft.loose = draft.items[0].key;
  }
  $("titlesOnly").checked = false;
  $("restoreDraft").hidden = true;
  $("suggestSources").disabled = !draft.favorites.length || g.pending;
  let offset = g.loose;
  for (const item of draft.items) {
    draft.starts.set(item.key, item.key === draft.loose ? 0 : offset);
    offset += item.count;
  }
  $("folderRoot").value = g.root;
  $("pattern").value = g.pattern;
  $("studioTitle").textContent = first ? "设置 Sidefold" : "分组管理";
  $("studioIntro").textContent = first
    ? "确认后才会创建分隔符并更新访达。已有收藏将全部保留。"
    : "在这里调整标题、目录和样式。确认后一次同步到访达。";
  $("groupPick").hidden = !!data.demo;
  $("discover").hidden = !first || g.pending;
  $("presets").replaceChildren(
    ...g.styles.map(([name, p]) => {
      const b = btn(sample(p, "示例", 1), () => {
        $("pattern").value = p;
        showExamples();
      });
      b.title = name;
      b.dataset.pattern = p;
      return b;
    }),
  );
  diagnostics(g);
  editDraft();
  studio.showModal();
  $("studioBody").scrollTop = 0;
  if (first) $("groupRows").querySelector("input")?.focus();
}
function diagnostics(g) {
  const eln = $("diagnostics");
  eln.hidden = !g.pending && !g.issues.length;
  eln.replaceChildren();
  if (g.pending)
    eln.append(
      el(
        "div",
        "",
        "检测到未完成的提交。恢复时只处理已登记的分隔符，其他收藏有变化时会暂停。",
      ),
      btn("检查并恢复", () => reviewRepair(true)),
    );
  for (const i of g.issues) eln.append(el("div", "", i.reason));
  if (
    !g.pending &&
    g.issues.some((i) => i.kind === "missing") &&
    !g.issues.some((i) => i.kind === "conflict")
  )
    eln.append(btn("修复缺失项", () => reviewRepair(false)));
}
function sample(pattern, name, n) {
  return pattern
    .replaceAll("{n}", String(n).padStart(2, "0"))
    .replaceAll("{name}", () => name);
}
function showExamples() {
  const p = $("pattern").value;
  for (const b of $("presets").children) setOpt(b, p === b.dataset.pattern);
  const list = draft.items.slice(0, 3);
  $("examples").replaceChildren(
    ...(list.length ? list : [{ name: "示例" }]).map((x, i) => {
      const line = el("div", "row");
      line.append(
        icon("folder"),
        el("span", "", sample(p, x.name || "新分组", i + 1)),
      );
      return line;
    }),
  );
}
function reorder(from, to) {
  if (from === to || from < 0 || to < 0 || to >= draft.items.length) return;
  const [g] = draft.items.splice(from, 1);
  draft.items.splice(to, 0, g);
  renderDraft();
  $("groupRows").children[to]?.scrollIntoView({ block: "nearest" });
}
$("titlesOnly").onchange = () => {
  message();
  renderDraft();
};
function renderDraft() {
  const parent = $("groupRows"),
    list = draft.items,
    toggle = $("titlesOnly");
  const removing = draft.original.items.some(
    (old) => !list.some((g) => g.key === old.key),
  );
  toggle.disabled = removing || !list.length || !draft.favorites.length;
  if (toggle.disabled) toggle.checked = false;
  $("placementHint").textContent = toggle.checked
    ? "按顺序选择每组的起始收藏。相同起点会让前一组留空。适合已相邻的离线收藏。"
    : removing
      ? "恢复待移除的标题后，可切换为只移动标题。"
      : "拖动手柄或用箭头排序。组内收藏会一起移动。";
  $("groupCount").textContent = String(list.length);
  parent.replaceChildren();
  $("addGroup").disabled = list.length >= draft.original.limit;
  $("clearTitles").hidden =
    toggle.checked || !draft.original.items.length || !list.length;
  for (const [idx, item] of list.entries()) {
    const row = el("div", "groupEdit"),
      grip = el("span", "studioGrip"),
      input = el("input");
    grip.append(icon("grip"));
    grip.title = "拖动调整分组顺序";
    grip.draggable = true;
    grip.ondragstart = (e) => {
      dragKey = item.key;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", item.name);
      row.classList.add("dragging");
    };
    grip.ondragend = () => {
      dragKey = null;
      row.classList.remove("dragging");
      document
        .querySelectorAll(".studioDrop")
        .forEach((x) => x.classList.remove("studioDrop"));
    };
    row.ondragover = (e) => {
      if (!dragKey) return;
      e.preventDefault();
      row.classList.add("studioDrop");
    };
    row.ondragleave = (e) => {
      if (!row.contains(e.relatedTarget)) row.classList.remove("studioDrop");
    };
    row.ondrop = (e) => {
      if (!dragKey) return;
      e.preventDefault();
      reorder(
        list.findIndex((x) => x.key === dragKey),
        idx,
      );
      dragKey = null;
      row.classList.remove("studioDrop");
    };
    input.value = item.name;
    input.placeholder = "输入组名";
    input.maxLength = 64;
    input.setAttribute("aria-label", "第 " + (idx + 1) + " 个组名");
    input.oninput = () => {
      item.name = input.value;
      showExamples();
      destinations();
      message();
    };
    input.onkeydown = (e) => {
      if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault();
        $("addGroup").click();
      }
    };
    const up = tool("up", "上移 " + item.name, () => reorder(idx, idx - 1)),
      down = tool("down", "下移 " + item.name, () => reorder(idx, idx + 1));
    up.disabled = idx === 0;
    down.disabled = idx === list.length - 1;
    const remove = tool("cross", "移除分组 " + item.name, () => {
      list.splice(idx, 1);
      if (draft.loose === item.key) draft.loose = loose;
      for (const [k, target] of Object.entries(draft.routes))
        if (target === item.key) delete draft.routes[k];
      renderDraft();
    });
    remove.className = "removeGroup";
    remove.disabled = toggle.checked && !!item.id;
    row.append(
      grip,
      input,
      el("small", "", item.count + " 项"),
      up,
      down,
      remove,
    );
    if (toggle.checked) {
      const start = el("select");
      start.setAttribute("aria-label", "第 " + (idx + 1) + " 组起始收藏");
      for (const [i, r] of draft.favorites.entries()) {
        const label = r.duplicate ? r.path || r.name : r.name;
        start.add(
          new Option(`从 ${i + 1} · ${label}（${r.device}）开始`, r.id),
        );
      }
      start.add(new Option("列表末尾（空组）", "@end"));
      start.selectedIndex = startOf(item);
      start.onchange = () => {
        draft.starts.set(item.key, start.selectedIndex);
        message();
        refreshCounts();
      };
      row.append(start);
    }
    parent.append(row);
  }
  if (!list.length)
    parent.append(
      el("p", "sub", "此布局没有分隔标题，所有收藏将归入“未分组”。"),
    );
  destinations();
  showExamples();
}
function startOf(item) {
  return draft.starts.get(item.key) ?? draft.favorites.length;
}
function refreshCounts() {
  if ($("titlesOnly").checked) {
    const end = draft.favorites.length;
    const starts = draft.items.map(startOf);
    const valid = starts.every((x, i) => !i || x >= starts[i - 1]);
    $("groupRows")
      .querySelectorAll("small")
      .forEach((n, i) => {
        n.textContent = valid
          ? (starts[i + 1] ?? end) - starts[i] + " 项"
          : "—";
      });
    $("destinations").textContent = valid
      ? starts[0]
        ? "未分组（顶部） · " + starts[0] + " 项"
        : ""
      : "请按访达顺序选择起始收藏。";
    return;
  }
  const counts = new Map(draft.items.map((x) => [x.key, x.count]));
  const add = (k, n) => {
    if (counts.has(k)) counts.set(k, counts.get(k) + n);
  };
  add(draft.loose, draft.original.loose);
  for (const x of draft.original.items)
    if (!counts.has(x.key)) add(draft.routes[x.key], x.count);
  [...$("groupRows").querySelectorAll("small")].forEach(
    (n, i) => (n.textContent = counts.get(draft.items[i].key) + " 项"),
  );
}
function destinations() {
  const target = $("destinations");
  target.replaceChildren();
  if ($("titlesOnly").checked) return refreshCounts();
  function optionRow(title, selected, onchange, restore) {
    const row = el("div", "route"),
      label = el("span", "", title),
      s = el("select");
    s.setAttribute("aria-label", title);
    s.add(new Option("未分组（顶部）", loose));
    for (const item of draft.items)
      s.add(new Option(item.name || "新分组", item.key));
    if (selected === undefined && draft.items.length) {
      const pending = new Option("请选择去向", "");
      pending.disabled = true;
      s.add(pending, 0);
      s.value = "";
    } else s.value = selected || loose;
    s.onchange = () => {
      onchange(s.value);
      refreshCounts();
    };
    row.append(label, s);
    if (restore) row.append(btn("恢复", restore));
    target.append(row);
  }
  if (draft.original.loose)
    optionRow(
      "原有未分组 · " + draft.original.loose + " 项",
      draft.loose,
      (v) => (draft.loose = v),
    );
  for (const old of draft.original.items) {
    if (draft.items.some((x) => x.key === old.key)) continue;
    const restore = () => {
      draft.items.splice(
        Math.min(draft.items.length, draft.original.items.indexOf(old)),
        0,
        { ...old },
      );
      delete draft.routes[old.key];
      renderDraft();
    };
    if (old.count) {
      if (!draft.items.length) draft.routes[old.key] = loose;
      optionRow(
        "移除“" + old.name + "”后，" + old.count + " 项移至",
        draft.routes[old.key],
        (v) => (draft.routes[old.key] = v),
        restore,
      );
    } else {
      const row = el("div", "between route");
      row.append(
        el("span", "", "将移除空组“" + old.name + "”"),
        btn("恢复", restore),
      );
      target.append(row);
    }
  }
  refreshCounts();
}
function editDraft() {
  reviewed = null;
  draft.expected = null;
  draft.assisted = null;
  $("finishTitles").hidden = true;
  draft.checkingOrder = false;
  studioMode = "draft";
  message();
  flipBusy(false);
  $("review").hidden = true;
  $("workspace").hidden = false;
  $("transfer").hidden = false;
  $("studioApply").textContent = "检查更改";
  $("studioBack").textContent = "取消";
  $("studioApply").hidden = !!draft.original.pending;
  renderDraft();
}
function bodyDraft() {
  const placement = $("titlesOnly").checked
    ? {
        starts: Object.fromEntries(
          draft.items.map((x) => [
            x.key,
            draft.favorites[startOf(x)]?.id ?? "@end",
          ]),
        ),
      }
    : { routes: draft.routes, loose: draft.loose };
  return {
    token: draft.token,
    root: $("folderRoot").value.trim(),
    pattern: $("pattern").value,
    items: draft.items.map((x) => ({ name: x.name.trim(), key: x.key })),
    ...placement,
  };
}
function reviewMode(mode, title, root, button) {
  studioMode = mode;
  $("workspace").hidden = true;
  $("transfer").hidden = true;
  $("review").hidden = false;
  $("finishTitles").hidden = true;
  $("studioApply").hidden = false;
  $("studioApply").textContent = button;
  $("studioBack").textContent = mode === "undo" ? "取消" : "返回修改";
  $("reviewTitle").textContent = title;
  $("reviewRoot").textContent = root;
  $("reviewRows").replaceChildren();
  $("reviewDiff").replaceChildren();
  $("studioBody").scrollTop = 0;
  message();
}
function detail(text) {
  $("reviewDiff").append(el("div", "", text));
}
async function checkAccess(row) {
  if (panelBusy || data.groups.pending || draft.token !== data.groups.token)
    return message("请重新载入分组。");
  if (!confirm("只读打开以下共享目录以检查访问权限，随后立即关闭。macOS 可能请求网络卷访问权限。\n\n" + row.path))
    return;
  const disabled = $("studioApply").disabled;
  flipBusy(true);
  message("正在检查目录访问，请留意 macOS 提示。");
  try {
    const result = await api("groups/access", {
      id: row.id, version: row.version, share: row.share,
      token: draft.token, confirm: true,
    });
    if (!result.readable) throw Error("请核对共享目录及系统权限。");
    message("目录可读取。请返回修改并重新检查换位。若访达仍拒绝移动，请使用分步换位。");
  } catch (e) {
    message(e.message);
  } finally {
    flipBusy(false);
    $("studioApply").disabled = disabled;
    updateStudioAccess();
  }
}
function previewMoves(plan) {
  detail(
    "预计移动 " +
      plan.count +
      " 条普通收藏。遇到访达拒绝时，会尝试移动其他项以达到相同顺序。",
  );
  const rows = new Map(draft.rows.map((r) => [r.id, r]));
  if (plan.risks.length) {
    detail("以下收藏可能受 macOS 限制，已连接的卷也可能受限。");
    for (const r of plan.risks)
      detail([r.group, rows.get(r.id)?.name, r.reason].join(" · "));
  }
  if (!plan.manual) return;
  draft.expected = plan.order.map((id) => rows.get(id));
  const shared = new Map();
  draft.expected.forEach((r, i) => {
    if (!data.demo && r.share && r.status === "已挂载" && r.id !== draft.rows[i].id && !shared.has(r.share))
      shared.set(r.share, r);
  });
  if (shared.size) {
    const checks = el("details", "accessChecks");
    checks.append(el("summary", "", "检查网络卷访问权限（可选）"));
    for (const row of shared.values())
      checks.append(btn("检查 " + row.path, () => checkAccess(row)));
    $("reviewDiff").append(checks);
  }
  if (plan.assisted) {
    const { guide, drag, draft: followup } = plan.assisted;
    draft.assisted = followup;
    detail("遇到两侧受限，可保留此窗口，分两步换位。");
    detail(guide);
    detail(drag.map((id) => {
      const row = rows.get(id);
      return row.duplicate && row.path ? row.path : row.name;
    }).join(" → "));
    detail(
      "回到此处检查标题位置。Sidefold 撤销仅恢复标题，访达拖排的收藏保留新顺序。",
    );
  } else {
    detail(plan.manual);
  }
}
// Always request another read-only preview. The original apply token is stale.
$("finishTitles").onclick = async () => {
  if (panelBusy || !draft?.assisted || $("finishTitles").hidden) return;
  const body = draft.assisted;
  flipBusy(true);
  reviewed = null;
  try {
    const r = await api("groups/preview", body);
    if (
      data.groups.pending ||
      data.groups.token !== body.token ||
      r.movePlan ||
      !r.starts ||
      r.create.length ||
      r.retire.length ||
      Object.keys(r.respell || {}).length ||
      r.removed?.length ||
      r.renamed || r.added ||
      r.root !== body.root ||
      r.items.length !== body.items.length ||
      r.items.some((item, i) => item.name !== body.items[i].name ||
        item.count !== draft.original.items.find((x) => x.key === body.items[i].key)?.count) ||
      !body.items.every((item) => r.starts[item.key] === body.starts[item.key])
    )
      throw Error("标题计划已变化，请关闭窗口重新核对。");
    draft.token = body.token;
    draft.finishing = true;
    draft.assisted = null;
    draft.checkingOrder = false;
    reviewed = { ...body, confirm: r.token };
    reviewMode("apply", "仅调整分隔标题", r.root, "确认只移动标题");
    $("studioBack").textContent = "取消";
    detail(
      "保留访达当前的普通收藏顺序。撤销本次操作只会将标题放回拖排后的位置。",
    );
    previewRows(r);
  } catch (e) {
    $("finishTitles").hidden = true;
    message(e.message);
  } finally {
    flipBusy(false);
    if (!reviewed) $("studioApply").disabled = true;
  }
};
function reviewRepair(pending) {
  reviewMode(
    pending ? "recover" : "repair",
    pending ? "恢复中断前的布局" : "修复缺失的分隔符",
    draft.original.root,
    pending ? "确认恢复" : "确认修复",
  );
  detail(
    pending
      ? "恢复时保留外部调整的普通收藏顺序，按原位置放回标题。纯排序期间误移除后重新添加的收藏，核对来源与原路径一致后将保留当前排列，请重新预览。"
      : "仅恢复已登记的空目录和标题，保留普通收藏。检测到同名冲突时会暂停。",
  );
}
function undoGroups() {
  const u = data.undo;
  if (!u || u.op !== "groups") return;
  openStudio();
  reviewed = { id: u.id, version: u.version, rev: data.rev };
  $("studioTitle").textContent = "撤销分组调整";
  $("studioIntro").textContent = "将恢复之前的组名、顺序、样式和收藏归属。";
  reviewMode("undo", "恢复前一次布局", u.root, "确认撤销");
  if (u.titlesOnly) {
    $("studioIntro").textContent = "仅还原分隔标题的位置。保留在访达手动拖排后的普通收藏顺序。";
    detail("标题将回到上次确认前的位置，请核对恢复后的收藏归属。");
  } else if (u.metadataOnly) {
    $("studioIntro").textContent = "将解除首次设置时的关联。";
    $("reviewRoot").textContent = data.groups.root;
    detail("保留已有的空文件夹、访达标题和普通收藏。下次打开时可以重新关联。");
  } else
    detail(
      u.previous.length
        ? u.previous.join("  →  ")
        : "移除本次创建的标题，所有收藏回到原有位置。",
    );
}
function previewRows(r) {
  if (r.loose) detail("未分组 · " + r.loose + " 项");
  for (const item of r.items) {
    const line = el("div", "previewLine");
    line.append(
      icon("folder"),
      el("span", "", item.file),
      el("small", "", item.count + " 项"),
    );
    $("reviewRows").append(line);
  }
}
function rangeText(section) {
  return (
    section.ranges.map(([a, b]) => (a === b ? a : a + "–" + b)).join("、") ||
    "空组"
  );
}
async function suggestSources(combine = false) {
  if (panelBusy) return;
  flipBusy(true);
  try {
    const proposal = await api("groups/suggest", { combine });
    if (proposal.draft.token !== draft.token)
      throw Error("访达已变化，请关闭后重新载入分组。");
    reviewed = proposal;
    reviewMode(
      "suggest",
      "按来源建议分组",
      $("folderRoot").value.trim(),
      combine ? "检查归并" : "填入草稿",
    );
    detail(
      "基于访达中已保存的 " +
        draft.favorites.length +
        " 项收藏。保留已有标题和空组，在每组内识别来源。",
    );
    if (proposal.repeats) {
      const switcher = btn(
        combine ? "改为保留原顺序" : "预览归并同源区段",
        () => suggestSources(!combine),
      );
      switcher.className = "sourceSwitch";
      $("reviewDiff").append(switcher);
    }
    detail(
      combine
        ? "归并会移动普通收藏。下方列出每组包含的原始序号，离线共享可能拒绝移动。"
        : "保留当前顺序。同一来源分散在多处时分别列出。填入后可修改组名和起点，或还原草稿。",
    );
    for (const section of proposal.sections) {
      const line = el("div", "previewLine");
      const name = el("div", "sourceName", section.name);
      const samples = section.ranges.map(([a]) => {
        const row = draft.favorites[a - 1];
        return row.duplicate && row.path ? row.path : row.name;
      });
      name.append(
        el(
          "div",
          "sub",
          samples.length
            ? "原序号 " + rangeText(section) + " · 起点 " + samples.join("、")
            : "保留原有空组",
        ),
      );
      line.append(icon("folder"), name, el("small", "", section.count + " 项"));
      $("reviewRows").append(line);
    }
  } catch (e) {
    message(e.message);
  } finally {
    flipBusy(false);
  }
}
$("suggestSources").onclick = () => suggestSources();
function fillSuggestion(plan) {
  const existing = new Map(draft.original.items.map((x) => [x.key, x]));
  const indices = new Map(draft.favorites.map((r, i) => [r.id, i]));
  indices.set("@end", draft.favorites.length);
  const starts = new Map(
    plan.items.map(({ key }) => [key, indices.get(plan.starts[key])]),
  );
  if ([...starts.values()].includes(undefined))
    throw Error("起始收藏已变化，请重新载入。");
  draft.backup ??= {
    items: draft.items,
    starts: draft.starts,
    loose: draft.loose,
    routes: draft.routes,
    checked: $("titlesOnly").checked,
  };
  draft.items = plan.items.map((x) => ({
    count: 0,
    ...existing.get(x.key),
    ...x,
  }));
  draft.starts = starts;
  draft.loose = loose;
  draft.routes = {};
  $("titlesOnly").checked = true;
  $("restoreDraft").hidden = false;
  editDraft();
  message("已填入建议。核对名称和起点后，点击“检查更改”。");
}
$("restoreDraft").onclick = () => {
  const { checked, ...saved } = draft.backup;
  Object.assign(draft, saved);
  delete draft.backup;
  $("titlesOnly").checked = checked;
  $("restoreDraft").hidden = true;
  editDraft();
};
$("discover").onclick = async () => {
  if (panelBusy) return;
  flipBusy(true);
  message("正在核对目录中的访达标题…");
  try {
    const body = {
      token: draft.token,
      root: $("folderRoot").value.trim(),
      pattern: $("pattern").value,
    };
    const r = await api("groups/discover", body);
    reviewed = { ...body, confirm: r.token };
    reviewMode(
      "adopt",
      "关联已有的 " + r.items.length + " 个标题",
      r.root,
      "确认关联",
    );
    detail(
      "请逐项核对。下面的空文件夹将交给 Sidefold 管理，今后删除或改名时会清理对应的空目录。",
    );
    detail("本次仅登记已有标题，保留访达顺序和 " + r.count + " 条普通收藏。");
    previewRows(r);
  } catch (e) {
    message(e.message);
  } finally {
    flipBusy(false);
  }
};
async function performLayout() {
  if (panelBusy) return;
  flipBusy(true);
  message("正在检查…");
  try {
    if (studioMode === "suggest" && reviewed.draft.starts) {
      fillSuggestion(reviewed.draft);
      return;
    }
    if (studioMode === "draft" || studioMode === "suggest") {
      const body =
          studioMode === "suggest"
            ? {
                ...reviewed.draft,
                root: $("folderRoot").value.trim(),
                pattern: $("pattern").value,
              }
            : bodyDraft(),
        r = await api("groups/preview", body);
      if (body.combineSources && r.combineSources !== body.combineSources)
        throw Error("请更新并重新打开 Sidefold，再预览来源归并。");
      if (body.starts && !r.starts)
        throw Error("请更新并重新打开 Sidefold，再按原顺序分组。");
      reviewed = { ...body, confirm: r.token };
      reviewMode(
        "apply",
        "即将同步 " + r.items.length + " 个分组",
        r.root,
        r.combineSources ? "确认归并并移动收藏" : "应用到访达",
      );
      if (r.starts) detail("只调整分隔标题，所有普通收藏保持原顺序。");
      if (r.movePlan) previewMoves(r.movePlan);
      if (r.combineSources) {
        detail("将移动普通收藏以归并同一来源。各组内按原顺序排列。");
        for (const s of r.sections)
          detail(s.name + " · 原序号 " + rangeText(s));
      }
      detail(
        "保留 " +
          r.count +
          " 条收藏 · 新建 " +
          r.create.length +
          " 个目录 · 移除 " +
          r.retire.length +
          " 个空目录",
      );
      for (const [old, name] of Object.entries(r.respell || {})) {
        detail(
          "大小写调整 · " +
            old.split("/").pop() +
            " → " +
            name.split("/").pop(),
        );
      }
      for (const g of r.removed)
        detail(
          "移除“" +
            g.name +
            "”" +
            (g.count ? "，" + g.count + " 条收藏移到“" + g.into + "”" : ""),
        );
      if (r.retire.length)
        detail("将清理的空目录包括“" + r.retire.join("”、“") + "”。");
      if (r.keep.length)
        detail("含有内容的目录将原地保留，包括“" + r.keep.join("”、“") + "”。");
      previewRows(r);
      return;
    }
    let op = "groups/" + studioMode,
      body = reviewed;
    if (studioMode === "undo") op = "undo";
    if (studioMode === "repair" || studioMode === "recover")
      body = { token: draft.token, confirm: true };
    if (!body) return;
    busy = true;
    reading = false;
    seq++;
    message("正在同步访达，请稍候…");
    const result = await api(op, body);
    busy = false;
    data = result;
    studio.close();
    scope = "";
    mode = "group";
    localStorage.view = mode;
    reset();
    connected();
    toast(
      result.warnings?.length
        ? result.warnings.join(" ")
        : "分组和分隔符已同步",
    );
  } catch (e) {
    message(e.message);
    if (studioMode === "apply") reviewed = null;
  } finally {
    busy = false;
    flipBusy(false);
    if (studioMode === "apply" && !reviewed) $("studioApply").disabled = true;
  }
}
$("studioApply").onclick = performLayout;
$("studioBack").onclick = () => {
  if (draft?.finishing || ["draft", "undo"].includes(studioMode)) studio.close();
  else editDraft();
};
$("closeStudio").onclick = () => studio.close();
studio.oncancel = (e) => {
  if (panelBusy) e.preventDefault();
};
studio.onclose = () => {
  draft = null;
  reviewed = null;
};
$("clearTitles").onclick = () => {
  draft.items = [];
  draft.loose = loose;
  draft.routes = {};
  $("folderRoot").value = draft.original.root;
  $("pattern").value = draft.original.pattern;
  renderDraft();
  $("studioBody").scrollTop = 0;
  message(
    "已在草稿中移除全部标题。应用后保留普通收藏及顺序。点取消可放弃调整。",
  );
};
$("addGroup").onclick = () => {
  if (draft.items.length >= draft.original.limit) return;
  draft.items.push(newItem());
  renderDraft();
  $("groupRows").lastElementChild.querySelector("input").focus();
};
$("groupPick").onclick = async () => {
  flipBusy(true);
  message("请在系统窗口中选择分隔符目录。");
  try {
    const r = await api("choose", {});
    if (r.path) $("folderRoot").value = r.path;
    message();
  } catch (e) {
    message(e.message);
  } finally {
    flipBusy(false);
  }
};
$("pattern").oninput = showExamples;
$("saveTemplate").onclick = () => {
  const doc = {
    kind: "sidefold.layout",
    version: 1,
    pattern: $("pattern").value,
    groups: draft.items.map((x) => x.name.trim()),
  };
  if (doc.groups.some((s) => !s)) {
    message("请先补全分组名称。");
    return;
  }
  const a = el("a");
  a.download = "Sidefold.layout.json";
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
  message("已导出组名、顺序和样式。模板中包含组名，请按需分享。");
};
$("loadTemplate").onclick = () => $("templateFile").click();
$("templateFile").onchange = async function () {
  const f = this.files[0];
  if (!f) return;
  try {
    if (f.size > 65536) throw Error();
    const doc = JSON.parse(await f.text());
    if (
      doc.kind !== "sidefold.layout" ||
      doc.version !== 1 ||
      typeof doc.pattern !== "string" ||
      !Array.isArray(doc.groups) ||
      doc.groups.length > 100 ||
      doc.groups.some(
        (x) => typeof x !== "string" || !x.trim() || x.length > 64,
      )
    )
      throw Error();
    const keep = new Map(
      draft.items.map((i) => [i.name.trim().normalize().toLowerCase(), i]),
    );
    const matched = new Set(),
      items = [];
    for (const name of doc.groups) {
      const key = name.trim().normalize().toLowerCase();
      if (matched.has(key)) throw Error();
      items.push(keep.get(key) || newItem(name));
      matched.add(key);
    }
    for (const [key, g] of keep)
      if (
        !matched.has(key) &&
        draft.original.items.some((x) => x.key === g.key)
      )
        items.push(g);
    if (items.length > 100) throw Error();
    draft.items = items;
    draft.routes = {};
    if (!items.some((i) => i.key === draft.loose)) draft.loose = loose;
    $("pattern").value = doc.pattern;
    renderDraft();
    message("已导入模板。已存在的其他组排在末尾，检查后再应用。");
  } catch {
    message("请选择有效的 Sidefold 布局模板。");
  } finally {
    this.value = "";
  }
};
function openPrefs() {
  $("settingsMsg").textContent = "";
  $("aliases").replaceChildren();
  const found = new Set();
  for (const r of data.rows) {
    if (r.header || (r.volume && !r.share) || found.has(r.device)) continue;
    found.add(r.device);
    const row = el("div", "row field"),
      input = el("input");
    input.value = r.device;
    input.setAttribute("aria-label", "显示名 " + r.device);
    input.maxLength = 48;
    const save = btn("保存", async () => {
      save.disabled = true;
      try {
        accept(
          await api("alias", {
            id: r.id,
            version: r.version,
            label: input.value,
          }),
        );
        openPrefs();
        $("settingsMsg").textContent = "已更新显示名。";
      } catch (e) {
        $("settingsMsg").textContent = e.message;
      } finally {
        save.disabled = false;
      }
    });
    row.append(
      icon(glyph(r.device, r.proto)),
      el("span", "", r.volume || "本机"),
      input,
      save,
    );
    $("aliases").append(row);
  }
  $("visibility").checked = data.agent;
  $("visibility").disabled = data.legacy || data.demo;
  $("visibilityNote").textContent = data.legacy
    ? "当前由原有自动显示服务管理，请通过原入口启停。"
    : "Sidefold 运行时检查受保护的外部收藏。";
  if (!$("settings").open) $("settings").showModal();
}
$("visibility").onchange = async () => {
  try {
    accept(await api("visibility", { enabled: $("visibility").checked }));
    openPrefs();
  } catch (e) {
    $("settingsMsg").textContent = e.message;
  }
};
$("settingsDone").onclick = () => $("settings").close();
start();
