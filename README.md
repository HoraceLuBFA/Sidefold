<p align="center"><img src="src/sidefold/web/icon.svg" width="82" alt="Sidefold"></p>

<h1 align="center">Sidefold</h1>

<p align="center"><b>给 Mac 访达的个人收藏分组，让分隔标题和组内收藏一起移动。</b></p>

<p align="center">
  <a href="https://github.com/HoraceLuBFA/Sidefold/releases/latest"><img src="https://img.shields.io/github/v/release/HoraceLuBFA/Sidefold?style=flat-square&color=2063db" alt="最新版"></a>
  <img src="https://img.shields.io/badge/macOS-14%2B-202938?style=flat-square" alt="macOS 14+ 构建目标">
  <img src="https://img.shields.io/badge/Apple%20Silicon%20%2B%20Intel-universal-187a64?style=flat-square" alt="Universal">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-606e82?style=flat-square" alt="MIT"></a>
</p>

<p align="center"><a href="https://github.com/HoraceLuBFA/Sidefold/releases/latest"><b>下载 Mac 应用</b></a> · <a href="docs/Guide.md">使用与迁移</a> · <a href="docs/MCP.md">MCP</a> · <a href="docs/Development.md">构建与测试</a></p>

把本机目录、NAS 共享和外接盘都放进访达后，同名文件夹很难区分。Sidefold 用一个空文件夹作为一组收藏的标题。你可以在本机网页里查路径、拖动分组、统一换样式，确认后把顺序同步到访达。折叠和筛选在管理面板里完成，访达保持原有的平铺列表。

![按分组查找、移动和编辑访达收藏。截图使用内置示例数据。](docs/images/panel.png)

## 三步开始

1. 从 [Releases](https://github.com/HoraceLuBFA/Sidefold/releases/latest) 下载 `Sidefold-…-universal.zip`，解压，把 `Sidefold.app` 放进“应用程序”并打开。运行环境已随应用打包。
2. 选择本机目录，点击“按来源建议分组”并核对各组起点，或手动分组。可以选用 8 种样式之一，也可以自定义 `{n} · {name}`。
3. 点“检查更改”，核对生成的标题、目录变化和各组数量，再点“应用到访达”。以后从菜单栏的侧边栏图标重新打开。

当前发布包采用本地临时签名，未经过 Apple 公证。首次运行如遇系统提示，先[核对下载文件](docs/Guide.md#安装与校验)，再按 [Apple 的打开指引](https://support.apple.com/zh-cn/guide/mac-help/mh40616/mac)操作。也可以安装 Xcode 命令行工具后从源码运行 `./Start.command`。

## 日常使用

- **按来源建议分组。** 自动识别相邻的本机、共享主机、云盘和外接卷收藏。默认保留原顺序。同一来源分散时，可单独预览[归并后的顺序](docs/Guide.md#按来源建议分组)。
- **按组调整。** 删除有收藏的组时，先指定收藏去向。改名、编号、换目录和重新排序可以一次提交。只清理由工具管理、身份吻合且仍为空的分隔目录。
- **只移动标题。** 收藏已经排好时，按每组的起始收藏插入分隔标题，保留普通收藏顺序。适合离线共享和系统入口。
- **整组换位。** 访达拒绝移动某条书签时，Sidefold 会核对现状并尝试移动另一侧。两侧都受限时，可在访达只拖动普通收藏，再由 Sidefold [核对顺序并归位标题](docs/Guide.md#整组换位时遇到访达限制)。对已挂载的共享，还可按需检查网络卷访问权限。
- **按来源查找。** 组合搜索设备、组名和路径，筛选同名或离线项目。可选恢复离线收藏的显示，按需连接 SMB 和 WebDAV。新安装默认关闭自动挂载。
- **带到另一台 Mac。** 导出组名、样式和排列顺序，到新 Mac 选择自己的目录并导入。已有空文件夹标题也可以直接关联。
- **预览和撤销。** 保存最近 20 次编辑记录。检测到标题缺失或提交中断时，面板提供修复或恢复入口。

<details>
  <summary>查看来源建议、分组管理与样式预览</summary>

![按来源建议分组，查看每组原始序号与起始位置](docs/images/sources.png)

![分组管理界面，左侧调整顺序，右侧预览统一样式](docs/images/groups.png)

</details>

## 本机运行

界面和服务仅通过本机回环地址通信。应用运行期间可从菜单栏复制[只读 MCP 配置](docs/MCP.md)，收藏写入与共享卷操作分别启用。想先试用，可用随包附带的演示模式，操作只影响临时示例。

```bash
/Applications/Sidefold.app/Contents/MacOS/Sidefold demo --open
```

构建目标为 macOS 14 及以上。访达读写依赖已弃用的系统接口和内部方法，系统大版本升级后建议先用 `doctor` 检查。实测范围见[版本说明](https://github.com/HoraceLuBFA/Sidefold/releases)。

## 相关项目

[**mysides-swift**](https://github.com/jeremy4971/mysides-swift) 提供收藏条目的命令行管理，[**sidebar-editor**](https://github.com/fabienconus/sidebar-editor) 支持批量添加边栏路径。Sidefold 关注分组、标题目录与成员顺序的联动，并提供可撤销的图形界面。

[MIT](LICENSE) · [报告问题](https://github.com/HoraceLuBFA/Sidefold/issues) · [贡献指南](docs/Development.md)
