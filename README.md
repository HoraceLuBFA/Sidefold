<p align="center"><img src="src/sidefold/web/icon.svg" width="72" alt="Sidefold"></p>

<h1 align="center">Sidefold</h1>

<p align="center"><b>给 Finder 侧边栏的个人收藏分组，按来源查找，按组排序。</b></p>

<p align="center">
  <a href="https://github.com/HoraceLuBFA/Sidefold/releases/latest"><img src="https://img.shields.io/github/v/release/HoraceLuBFA/Sidefold?style=flat-square&color=2063db" alt="最新版"></a>
  <img src="https://img.shields.io/badge/macOS-14%2B-202938?style=flat-square" alt="macOS 14+ 构建目标">
  <img src="https://img.shields.io/badge/Apple%20Silicon%20%2B%20Intel-universal-187a64?style=flat-square" alt="Universal">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-606e82?style=flat-square" alt="MIT"></a>
</p>

<p align="center"><a href="https://github.com/HoraceLuBFA/Sidefold/releases/latest"><b>下载 Mac 应用</b></a> · <a href="docs/Guide.md">使用与迁移</a> · <a href="docs/MCP.md">MCP 接入</a> · <a href="docs/Development.md">从源码运行</a></p>

Sidefold 用本机空文件夹作为分隔标题，把本机、NAS、云盘和外接盘的收藏分开。你可以在浏览器的本机面板里搜索、折叠和重排分组。排序只改变侧边栏中的位置，原文件夹留在原处。

![Sidefold 管理面板，按分组查看本机、NAS 和外接盘收藏的完整路径](docs/images/panel.png)

## 第一次分组

1. **安装应用。** 从 [Releases](https://github.com/HoraceLuBFA/Sidefold/releases/latest) 下载通用 ZIP 和 `SHA256SUMS.txt`。按[安装指引](docs/Guide.md#安装与校验)校验后，解压并将 `Sidefold.app` 放入“应用程序”。发行包采用本地临时签名，未经 Apple 公证。
2. **生成草稿。** 打开 Sidefold，选择分隔标题的存放目录，默认是 `~/Sidefold Dividers`。点“按来源建议分组”，核对各组起点后点“填入草稿”。默认保留收藏原顺序。
3. **预览并应用。** 调整组名和样式，点“检查更改”，核对各组数量和目录变化，再点“应用到访达”。以后从菜单栏打开面板。

<details>
  <summary>查看来源建议和标题样式</summary>

![按来源建议分组](docs/images/sources.png)

![分组顺序和标题样式预览](docs/images/groups.png)

</details>

<details>
  <summary>先用示例收藏试一试</summary>

在终端运行以下命令，操作只影响临时示例。若应用装在个人目录，请将 `/Applications` 换成 `~/Applications`。按 `Control-C` 结束演示。

```bash
/Applications/Sidefold.app/Contents/MacOS/Sidefold demo --open
```

</details>

## 常用操作

| 想做什么 | 在面板里怎么做 |
| --- | --- |
| 区分同名收藏 | 按 `⌘K` 搜设备、组名或完整路径，用空格组合关键词。 |
| 移动整组 | 在“分组管理”中拖动手柄或点上下箭头。 |
| 保留现有顺序 | 勾选“只移动标题，保留收藏顺序”，为每组选起始收藏。 |
| 撤回更改 | 点顶部的“撤销”，可依次回退最近 20 次收藏和分组编辑。 |
| 自动恢复隐藏的收藏 | 点收藏旁的盾牌。自动连接共享可在[挂载面板](docs/Guide.md#跨设备与网络卷)单独开启。 |
| 换一台 Mac | [导出并导入模板](docs/Guide.md#在另一台-mac-复用)，复用组名、顺序和样式。每台 Mac 各自保留收藏路径。 |
| 接入 Codex | 从菜单栏复制[只读 MCP 配置](docs/MCP.md)。按需分别启用收藏写入和网络卷操作。 |

## NAS 已挂载，整组移动仍失败？

先确认面板显示“已恢复原布局”。若显示“暂停写入”，请先[检查并恢复](docs/Guide.md#恢复更新和移除)。

1. **先检查权限。** 在换位预览中展开“检查网络卷访问权限（可选）”，选择共享目录并确认只读检查。如 macOS 请求授权，核对应用名称后再决定是否允许。目录可读取后，点“返回修改”，重新预览并提交。
2. **两侧仍受限时，[按提示分步换位](docs/Guide.md#整组换位时遇到访达限制)。** 保留标题原位，只在访达侧边栏内拖动指定收藏。回到面板点“检查标题位置”，再点“确认只移动标题”。此时撤销仅还原标题。

> 访问检查最多等待 60 秒。若面板提示超时，而 macOS 授权窗口仍在，请先在系统窗口中完成选择，再重新检查。

---

[更新与恢复](docs/Guide.md#恢复更新和移除) · [报告问题](https://github.com/HoraceLuBFA/Sidefold/issues) · [贡献指南](docs/Development.md#提交改动) · [MIT](LICENSE)
