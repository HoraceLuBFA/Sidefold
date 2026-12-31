# 开发、验证与发布

[返回首页](../README.md) · [MCP](MCP.md) · [使用说明](Guide.md)

## 从源码启动

构建目标为 macOS 14 及以上，使用 Xcode 命令行工具、支持 macOS 14 的 SDK 和 Python 3.9 或更新版本。面板使用原生 HTML、CSS 和 JavaScript。服务端运行时只依赖 Python 标准库，原生助手调用 macOS 框架。

```bash
git clone https://github.com/HoraceLuBFA/Sidefold.git
cd Sidefold
./Start.command
```

初次运行会在 `build/native` 编译原生组件，然后打开本机面板。保留这个终端窗口，用 `Control-C` 停止。已有菜单栏应用运行时会使用当前服务。开发新功能建议使用独立的临时示例。

```bash
./scripts/sidefold demo --open
```

从另一终端打开正在运行的标准服务，可用 `./scripts/sidefold open`。执行 `./scripts/sidefold doctor` 只读检查组件签名、列表读取和分组健康。`./scripts/sidefold list` 输出当前服务中的分组及收藏 JSON，包含私人路径。

## 实现

- `native/bridge.m` 通过 `LSSharedFileList` 获取真实条目、比较 UUID 和书签并执行更新。部分操作依赖 macOS 内部选择器。系统版本变化可能影响兼容性。程序直接向系统服务提交单项操作，保留其他收藏的书签，完成后回读验证。
- `src/sidefold/groups.py` 为分组保留稳定键，关联标题 UUID 和空目录的设备号、文件号。预览绑定当前列表和目录状态。应用时先准备新目录，再更新标题和顺序，最后清理原先登记的空目录。提交过程使用恢复日志，遇到并发改动时保留现场。排序以带权最长公共子序列减少操作，优先保持系统入口。
- `src/sidefold/suggestions.py` 按原有分组边界划分连续来源。默认布局使用起点，选择归并后在预览和提交时重新计算方案并核对。
- `src/sidefold/editor.py` 解析本机书签和挂载表，处理收藏、历史、别名和共享。`native/VolumeMount.m` 使用 NetFS 的无对话框选项，卸载只接受单个卷的挂载点。`native/FinderFavorites.m` 只对用户保护名单里的隐藏条目尝试恢复显示。
- `src/sidefold/server.py` 绑定 `127.0.0.1`。标准启动时生成新访问密钥，只有当前用户可读取本机服务文件。请求校验 Host、Origin、密钥和 JSON 类型。原有套接字安装可以使用 `serve --launchd-port PORT` 对接名为 `Web` 的本机 launchd 套接字。日常安装使用菜单栏应用即可。
- `native/Menu.m` 提供菜单栏入口。`src/sidefold/mcp.py` 通过标准输入输出提供 JSON-RPC 工具，与页面共享相同的本机校验和提交逻辑。

## 网络卷权限与换位

卷已挂载、应用能够读取目录、系统允许移动收藏是三个独立检查。参考 Apple 的[网络卷用途说明](https://developer.apple.com/documentation/bundleresources/information-property-list/nsnetworkvolumesusagedescription)和[文件系统权限说明](https://developer.apple.com/forums/thread/678819)。系统依据实际调用链和代码签名识别请求程序。GUI、兼容套接字与独立命令行的授权归属可能不同，本地临时签名更新后也可能重新提示。

面板的 `/groups/access` 要求确认、最新组令牌、原 UUID、版本和已挂载的共享标识。服务从实际收藏读取路径，沿用执行移动的 bridge 进程启动方式，原生端限制挂载类型并检查文件系统标识。成功只表示目录可读。Apple 在 [Core Services](https://developer.apple.com/documentation/coreservices/carbon_core/carbon_core_functions) 中已将 `LSSharedFileListItemMove` 标记为弃用。[Finder Sync](https://developer.apple.com/documentation/findersync) 提供同步状态和交互扩展，公开接口中缺少重排既有收藏的授权操作。保留人工换位与独立标题确认，避免坐标拖动及直接写入系统数据库。

## 测试

整组移动分两次选择稳定子序列。先固定系统入口，再依次最大化保留的高风险收藏数和普通收藏总数，最后安排标题。原生助手退出码 2 表示移动调用返回错误，回读一致后才允许固定该项并重新规划。退出码 3 表示写入前快照冲突。恢复日志在调用前记录可能的前后顺序，明确拒绝时在回读前撤回这次写入假设。隔离的原生测试同时覆盖过期顺序拒绝、注入单项拒绝后的真实换位和撤销。

```bash
./scripts/check.sh
```

该命令运行隔离服务、模拟收藏、目录和权限测试。macOS 上还会编译通用原生组件，并用仅校验模式测试网络地址和卸载目标。安装 Node.js 后会额外执行前端语法和分组草稿测试。Python 格式检查可用 `ruff check src tests` 和 `ruff format --check src tests`。

官方 MCP Python SDK 仅用于可选的互操作测试，建议放到单独的 Python 3.12 环境中。

```bash
python3.12 -m venv build/mcp-env
build/mcp-env/bin/python -m pip install 'mcp>=1,<2'
PYTHONPATH=src build/mcp-env/bin/python tests/mcp_smoke.py
```

**真实访达集成测试会临时修改当前账户的收藏。** 请用单独的测试账户，先关闭其他编辑器。执行下面两步会在列表末尾添加两个测试组和一个临时收藏，再移除分组并逐步撤销。测试逐步核对原有 UUID、顺序及书签。请在同一终端执行，保留测试目录直至验证完成。

```bash
./scripts/build-native.sh
scratch="$(mktemp -d)"
export SIDEFOLD_HOME="$(cd "$scratch" && pwd -P)/Roundtrip"
export SIDEFOLD_NATIVE_TEST=1 PYTHONPATH="$PWD/src"
/usr/bin/python3 tests/native_roundtrip.py exercise
/usr/bin/python3 tests/native_roundtrip.py finish
unset SIDEFOLD_HOME SIDEFOLD_NATIVE_TEST PYTHONPATH
```

中断时，在相同环境和测试目录下使用 `tests/native_roundtrip.py restore` 检查并撤回测试。遇到意外的外部变化时，先核对现场。仓库的 [Verify macOS](../.github/workflows/verify.yml) 仅供手动运行，在临时的 GitHub 托管 Mac 上测试源码、原生接口和可选的已发布安装包。

## 构建通用应用

使用来自 [Python.org](https://www.python.org/downloads/macos/) 的 **universal2** Python，以及支持 arm64 和 x86_64 的工具链。1.2.0 使用 Python 3.14.11 和 PyInstaller 6.22.3。构建专用环境只需安装 PyInstaller。

```bash
python3.14 -m venv build/release-env
export PYTHON="$PWD/build/release-env/bin/python"
"$PYTHON" -m pip install 'pyinstaller==6.22.3'
./scripts/freeze.sh
./scripts/app.sh
./scripts/package.sh
```

构建脚本使用本地临时签名，打包脚本检查版本、两种架构、代码签名、ZIP 校验和及全新解压后的服务。应用和 `SHA256SUMS.txt` 输出到 `dist/`。从 GitHub 发布页重新下载后，可用 `./scripts/verify-download.sh /path/to/downloads` 再次验证。应用内 `Contents/Resources/Licenses` 随附项目和运行环境的许可文件，参阅 [PyInstaller 许可说明](https://pyinstaller.org/en/stable/license.html)。

源代码与发行包分开维护。发布时保持 `src/sidefold/__init__.py` 和 `native/Info.plist` 版本一致，核对 Git 差异、隐私信息、发布包和签名后打版本标签。只上传对应的通用 ZIP 与校验文件。

## 提交改动

请用示例数据复现问题，记录 macOS 版本、处理器架构、复现步骤和预期结果。涉及分组写入或撤销时，附上失败分支和原始收藏保持一致的回归测试。请从日志和截图中去除用户名、目录、服务器地址和密钥。访问凭证、书签数据库、撤销记录和启动 HTML 都应留在本机。
