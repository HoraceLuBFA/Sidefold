# 接入 MCP

[返回首页](../README.md) · [MCP 工具规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

先打开 Sidefold，再点菜单栏图标，选择“复制只读 MCP 配置”。把复制的 `sidefold` 条目合并进客户端已有的 `mcpServers`。支持标准输入输出（stdio）的客户端可以直接启动该进程。应用放在系统“应用程序”目录时，对应配置如下。

```json
{
  "mcpServers": {
    "sidefold": {
      "command": "/Applications/Sidefold.app/Contents/MacOS/Sidefold",
      "args": ["mcp"]
    }
  }
}
```

使用源码时，`command` 填写本机 `scripts/sidefold` 的完整绝对路径，参数保持一致。先用 `./Start.command` 启动服务。MCP 进程复用本机服务的访问凭证，无需把访问密钥写进客户端。面板里的目录、主机别名和路径会返回给发起调用的客户端，请按客户端的数据处理方式选择授权范围。

## 按需开放工具

| 参数 | 工具 | 行为 |
| --- | --- | --- |
| `mcp` | `groups` | 获取分组、归属数量、分隔符目录、诊断及可直接修改的 `draft`。 |
| `mcp` | `favorites` | 查询普通收藏、路径、版本和上次可撤销操作。可传 `query`，空格分隔多个关键词。 |
| `mcp` | `shares` | 查看已登记的共享和状态。读取动作只查询本机。 |
| `mcp` | `preview_groups` | 校验分组草稿，返回目录计划与预览令牌。 |
| `mcp` | `suggest_groups` | 按来源生成可预览的草稿和各段的原始序号。 |
| 增加 `--write` | `apply_groups`、`favorite_change`、`undo` | 提交分组、增删或移动收藏、修改路径与显示保护、撤销。 |
| 增加 `--volumes` | `share_action` | 对当前清单中的共享挂载或正常卸载。 |

默认只读。要授权收藏写入，把 `args` 改成 `["mcp", "--write"]`。只需要管理卷时可以选 `["mcp", "--volumes"]`。两种权限可以组合。请让客户端在每次写入或卸载前展示实际目标并请求确认。预览令牌用于绑定本次计划与当前状态，人工批准由客户端负责。

## 分组调用示例

1. 调用 `groups({})`，保留结果中的整个 `draft`。其中 `root` 和 `token` 来自当前机器。
2. 修改 `draft.pattern`，例如设成 `"{n} · {name}"`。重排 `draft.items` 时一起保留每组的 `key`。给新组分配唯一键，例如 `{"key":"@new1","name":"Studio"}`。删除有成员的组时，在 `draft.routes` 里为每个被删除的键指定目标键，移到未分组用 `@loose`。可用 `draft.loose` 安排原有未分组收藏。
3. 调用 `preview_groups({draft})`。向用户展示组内数量、`create`、`retire`、`keep` 和 `respell`。用户确认后，向 `apply_groups` 传入原样的 `draft` 和 `confirm`，后者使用本次**预览结果**的 `token`。遇到变化时重新读取和预览。
4. 调用 `favorites({})` 检查结果。撤销时向 `undo` 提交顶层 `rev` 和返回的 `undo.id`、`undo.version`。撤销后即使组名和顺序恢复原样，目录状态也可能已经变化。再次提交前请重新读取草稿并预览。

普通收藏顺序变化时，`preview_groups` 还会返回 `movePlan`。展示首选方案预计移动的普通收藏数 `count`，按 `risks` 中的 `id`、`group`、`reason` 提示可能受限的项目。路径提示仅供预估。用户确认的是最终顺序，访达拒绝移动时，服务可在回读核对后改为移动另一侧的收藏。请一并展示成功响应中的 `warnings`。

适合在访达直接拖排的单组换位还会提供 `movePlan.manual` 和包含标题 UUID 的目标序列 `movePlan.order`。手动调整后，重新读取 `groups` 和 `favorites` 核对顺序、分组数量及版本。若 `recoveryPending` 为真，先在面板完成恢复。

若两侧都受限，可选用 `movePlan.assisted` 分两步完成单组换位。沿用原有只读预览和写入工具。

1. 展示 `guide` 和 `drag` 对应的有序收藏清单。保持标题原位，在访达按顺序将这些普通收藏拖到 `before` 对应的标题上方，`@end` 表示个人收藏末尾。这条路径和包含标题的 `manual` 是两种独立操作。
2. 重新读取 `groups`。仅在状态正常且 `groups.draft.token` 与 `assisted.draft.token` 完全一致时，将 **原样的** `assisted.draft` 交给 `preview_groups`。有差异时请核对现场，保留原草稿中的校验值。
3. 核对新预览含 `starts`、无 `movePlan`，各组数量符合预期。确认后向 `apply_groups` 传入这份标题草稿和新预览的令牌。核对最终 `movePlan.order`。此步的 `undo` 仅撤销标题调整，普通收藏留在访达拖排后的位置。

1.2.0 沿用 1.1.1 的工具名、输入参数和权限开关。`movePlan` 与 `assisted` 均为可选字段。旧服务缺少分步方案时可沿用 `manual`。若 `favorites.undo.titlesOnly` 为真，请明确告知用户撤销仅还原标题。升级后重新连接 MCP，获取新草稿和预览令牌。令牌随顺序、配置、标题和普通收藏书签、显示与系统标志变化而变化。重新添加同路径的收藏后请丢弃旧草稿。网络卷访问检查由用户在面板发起，MCP 权限保持原样。

`favorite_change` 需要最新的 `rev`。除新增外还需普通收藏的 `id` 和 `version`。新增与移动的 `header` 使用分组的访达 `id` 或 `@loose`。新增和改路径用 `path`，移动可以用 `before` 指定组内目标收藏的 `id`。保护开关使用布尔值 `enabled`。

### 自动识别来源

先调用 `suggest_groups({})`。返回的 `sections` 按顺序列出标题、收藏数量和从 1 开始的闭区间 `ranges`，`repeats` 是各组中同一来源再次出现的区段数。把 `draft` 传给 `preview_groups`，核对起点与目录计划。默认草稿只移动分隔标题，可以先修改名称、目录和样式。

如需比较归并方案，且 `repeats` 大于零，可另行调用 `suggest_groups({"combine": true})`。该草稿含 `combineSources`，需要保留原有键和顺序。每个已有组内，同源收藏按出现顺序集中到一起。请展示原始区段和将发生的重排，确认用户选择了移动普通收藏，再使用对应预览令牌和 `--write` 权限提交。切换方案后重新预览。

### 按当前顺序只移动标题

对于已连续排列的本机目录和离线共享，可给 `draft` 增加 `starts`，让所有普通收藏保持原顺序。以首次设置为例，先读取 `groups({})` 的草稿和未筛选的 `favorites({})` 清单。假设第 4 项起属于网络共享，可按以下方式填写草稿。

```js
draft.items = [{ key: "@local", name: "本机" }, { key: "@nas", name: "共享" }]
draft.starts = { "@local": items[0].id, "@nas": items[3].id }
```

每个分组键都要对应一个普通收藏 ID 或 `@end`（列表末尾）。按 `draft.items` 的顺序指定起点，允许重复，前一组会留空。第一组之前的收藏保持未分组。保留已有分组键，省略 `loose` 和 `routes`。用 `preview_groups` 核对返回的 `starts`、组内数量和目录计划，确认后按上面的流程提交。一次 `undo` 可撤销整次分组。此流程只需要收藏写入权限。

`share_action` 只接受 `shares` 返回的 `key`、`stamp` 及 `action`（`mount` 或 `unmount`）。卸载需要额外提交 `confirm: true`。同一卷上的所有使用者都会受影响。卸载成功后默认暂停该共享的自动连接。

## 验证

在可信的只读客户端中，可以要求“列出分组及各组收藏数量，再预览编号样式，保持当前布局”。开发者可以用 [SDK 互操作测试](Development.md) 验证权限分离、预览、写入和撤销。
