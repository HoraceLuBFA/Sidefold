// Exercise the draft event handlers with a tiny DOM fixture and no npm dependencies.
const assert = require("node:assert/strict");
const fs = require("fs"),
  vm = require("vm");
const nodes = {};
class E {
  constructor(tag, text = "") {
    this.tag = tag;
    this.children = [];
    this.textContent = text;
  }
  append(...xx) {
    this.children.push(...xx);
  }
  replaceChildren(...xx) {
    this.children = xx;
  }
  setAttribute() {}
  prepend() {}
  add() {}
  showModal() {}
  querySelectorAll(t) {
    return this.children
      .flatMap((c) => c.children || [])
      .filter((x) => x.tag === t);
  }
}
const $ = (id) => (nodes[id] ??= new E(id));
const el = (t, cls, txt) => new E(t, txt);
const btn = (name, fn) => ({ name, click: fn });
const groups = {
  ready: true,
  loose: 0,
  token: "demo",
  limit: 100,
  root: "/tmp",
  pattern: "{name}",
  styles: [],
  issues: [],
  items: ["A", "B", "C"].map((name, i) => ({
    name,
    key: "@" + name,
    id: "header" + i,
    count: 2,
  })),
};
const data = {
  groups,
  rows: groups.items.flatMap((g, i) => [
    { ...g, header: true },
    ...[1, 2].map((j) => ({
      id: "f" + (i * 2 + j),
      name: "entry",
      device: "demo",
    })),
  ]),
};
const ctx = vm.createContext({
  $,
  el,
  document: { createTextNode: (text) => new E("text", text) },
  data,
  icon: () => new E("span"),
  btn,
  tool: (_, n, fn) => btn(n, fn),
  busy: false,
  Option: class {},
  start: () => {},
});
vm.runInContext(fs.readFileSync("src/sidefold/web/groups.js", "utf8"), ctx);
for (const idx of [-1, 0, 1, 2]) {
  ctx.openStudio();
  if (idx >= 0) {
    $("groupRows").children[idx].children[5].click();
    $("destinations").children[0].children[2].click();
  }
  $("titlesOnly").checked = true;
  $("titlesOnly").onchange();
  assert.deepEqual(
    { ...ctx.bodyDraft().starts },
    { "@A": "f1", "@B": "f3", "@C": "f5" },
  );
  assert.deepEqual(
    $("groupRows")
      .querySelectorAll("small")
      .map((n) => n.textContent),
    ["2 项", "2 项", "2 项"],
  );
}
console.log("PASS restoring title positions and counts");
ctx.openStudio();
ctx.reviewMode("apply", "review", "/tmp", "apply");
const swapped = [...data.rows.slice(3), ...data.rows.slice(0, 3)];
ctx.previewMoves({
  count: 2,
  risks: [{ id: "f1", group: "A", reason: "外部卷" }],
  manual: "将 A 拖到末尾",
  order: swapped.map((row) => row.id),
});
const details = $("reviewDiff").children.map((x) => x.textContent).join(" ");
assert.match(details, /2 条普通收藏/);
assert.match(details, /A · entry · 外部卷/);
assert.match(details, /将 A 拖到末尾/);
$("studio").open = true;
data.groups = { ...groups, token: "changed" };
data.rows = swapped.map((r) => ({ ...r }));
data.rows[1].version = "changed";
ctx.updateStudioAccess();
assert.equal($("studioApply").disabled, true);
assert.match($("studioMsg").textContent, /重新核对/);
data.rows = [...swapped].reverse();
ctx.updateStudioAccess();
assert.match($("studioMsg").textContent, /继续拖排/);
data.groups.pending = true;
ctx.updateStudioAccess();
assert.match($("studioMsg").textContent, /暂停拖排/);
data.groups.pending = false;
data.rows = swapped;
ctx.updateStudioAccess();
assert.match($("studioMsg").textContent, /与预览一致/);
data.groups = groups;
data.rows = [...swapped.slice(-3), ...swapped.slice(0, -3)];
ctx.updateStudioAccess();
assert.match($("studioMsg").textContent, /回到原顺序/);
assert.equal($("studioApply").disabled, true);
console.log("PASS move risks, manual order and bookmark version checks");

async function checkAssistedPreview() {
  const body = {
    token: "interim",
    items: groups.items.slice(1).concat(groups.items[0]),
    starts: { "@B": "f3", "@C": "f5", "@A": "f1" },
  };
  ctx.previewMoves({
    count: 2,
    risks: [],
    manual: "标题和收藏",
    order: swapped.map((row) => row.id),
    assisted: { draft: body, guide: "只拖收藏", drag: ["f1", "f2"] },
  });
  data.groups = { ...groups, token: "partial" };
  data.rows = [data.rows[0], ...swapped.slice(0, -3), ...swapped.slice(-2)];
  const last = data.rows.pop();
  last.path = "/Volumes/Demo/Sample";
  ctx.updateStudioAccess();
  assert.match($("studioMsg").textContent, /请暂停拖排/);
  assert.equal($("finishTitles").hidden, true);
  data.rows.push({ ...last, id: "replaced" });
  ctx.updateStudioAccess();
  assert.match($("studioMsg").textContent, /新标识/);
  data.rows.pop();
  data.rows.push(last);
  ctx.updateStudioAccess();
  assert.equal($("finishTitles").hidden, true);
  data.groups.token = body.token;
  ctx.updateStudioAccess();
  assert.equal($("finishTitles").hidden, false);
  assert.equal($("studioApply").disabled, true);
  const calls = [];
  ctx.api = async () => ({ ...body, token: "invalid", create: [], retire: [],
    items: body.items.map((item) => ({ ...item, count: 0 })) });
  await $("finishTitles").onclick();
  assert.equal($("studioApply").disabled, true);
  assert.match($("studioMsg").textContent, /计划已变化/);
  ctx.updateStudioAccess();
  ctx.api = async (op, payload) => {
    calls.push(op);
    assert.deepEqual(payload, body);
    return { ...body, token: "reviewed", create: [], retire: [] };
  };
  await $("finishTitles").onclick();
  assert.deepEqual(calls, ["groups/preview"]);
  assert.equal($("finishTitles").hidden, true);
  assert.equal($("studioApply").textContent, "确认只移动标题");
  assert.equal($("studioApply").disabled, false);
  data.groups.token = "newer";
  data.rows.pop();
  ctx.updateStudioAccess();
  assert.equal($("studioApply").disabled, true);
  assert.match($("studioMsg").textContent, /请暂停拖排/);
  console.log("PASS assisted review, missing rows and stale confirmation");
  const selected = { id: "sample", path: "/Volumes/Media/Sample", share: "demo", version: "v" };
  data.groups = groups;
  ctx.confirm = () => false;
  ctx.api = async () => { throw Error("unexpected call"); };
  ctx.editDraft();
  data.groups = { ...groups, token: "interim" };
  await ctx.checkAccess(selected);
  ctx.confirm = () => true;
  let access = 0;
  ctx.api = async (op, request) => {
    access++;
    assert.equal(op, "groups/access");
    assert.equal(request.id, selected.id);
    assert.equal(request.confirm, true);
    assert.equal(request.path, undefined);
    return { readable: true };
  };
  await ctx.checkAccess(selected);
  assert.equal(access, 1);
  assert.match($("studioMsg").textContent, /目录可读取/);
  console.log("PASS explicit access check sends only the selected bookmark reference");
}
checkAssistedPreview().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
