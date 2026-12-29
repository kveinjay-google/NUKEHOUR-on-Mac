# NUKE HOUR · Windows x64 原生适配

从 [Windows QA 构建与操作](windows/README.md) 开始。开发分支为 `port/windows-x64-25`，基线是 [Mac 1.0.25 PublicClean](https://github.com/kveinjay-google/NUKEHOUR-on-Mac/commit/8927e72172f14731bc87545e127e8685376568d2)。根目录 README 和 2,499 份原始文件保留发行时的内容。Windows 入口位于 `windows/build_qa.py`，启动程序在其输出的 `qa/engine/bin/NukeHour.exe`。原始编译目录缺少必要的数据布局。

## 验证进度

2026 年 12 月 29 日在 macOS 用同版清单输入完成 x64 交叉编译。核对了四个 x64 程序、六个原生 DLL、50 项 NuGet 依赖和 315 个可建造单位的图标。组装检查独立复用已编译的二进制，4,809 项编译输入逐字节一致，2,746 项运行文件通过静态检查。四份旧存档结构和联机规则均通过核对。性能分析器通过六项合成数据测试。

尚待 Windows 从头编译、启动游戏和实测。当前无 Windows 签名安装包、实机帧率、联机开局或实际读写存档的结论。未验证的入口包括 Windows Python 库存检查、文件锁、COM 文件对话框、窗口焦点、渲染、音频及原生输入。

## Windows 开发接手

在新检出的工作副本上记录 `git rev-parse HEAD`，从该提交切出本地开发分支。先复现 QA 基线，保留构建日志和本地摘要。把改动限制在 Windows 适配目录，保持根目录发行源码和兼容性标识可核对。开发中的新补丁先复核差异和摘要，避免改动玩家档案。禁止向仓库添加游戏资产、玩家数据、机器配置、证书、运行记录或生成文件。

优先检验启动与退出、玩家自有资源导入、实际渲染和键鼠、保存恢复续玩、局域网与隔离服务器，再做[同场景帧时间采样](windows/perf/README.md)。对于出现的卡顿，结合 CPU、GPU、磁盘与 GC 跟踪逐项定位。每次只改一个瓶颈，在相同视角与相同波次重新测量。以三轮中位数、P95/P99、慢帧、内存和回归结果判断改动能否保留。

## 对照资料

- [原始公开版源码包](https://download.ra2ios.com/NUKE-HOUR-PublicClean-1.0.25-source.zip) 的 SHA-256 为 `b84d9eb4a509f31a8a5e578ebf2255e1cbaadd8f3e411b17aae01da7415739cc`。
- 根目录 `check_windows.py` 提供原始 Mac ZIP 和旧版未改动启动器的只读对照。它还会查找历史自包含运行库。新的 QA 构建依赖已安装的运行时，另由构建脚本按 `windows/origin.json` 核验适配后的启动器。
- 对应的[苹果移动端源码](https://github.com/kveinjay-google/NUKEHOUR/commit/130f504bc216280a3868fb6af600c812d6c6c6ed)和[安卓 233 候选源码](https://github.com/kveinjay-google/NUKE-HOUR-Android/commit/5ed1b18da7c95854345470f17c29f0937a76a131)供校对共享规则和存档结构。各端独立处理平台入口、原生库和资源授权。
