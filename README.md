# Desktop Kit · 独立工作环境

在自己的电脑上创建一台 Debian 桌面和一台 OpenWrt 网关。桌面配置、软件清单和出站规则来自同一套模板。每台电脑独立下载官方镜像、创建虚拟磁盘并生成本地凭据。

| 平台 | 安装入口 | 虚拟化 |
| --- | --- | --- |
| Windows x64 | [全新安装](isolated-ai-desktop/references/install.md) | QEMU，优先使用 WHPX |
| Ubuntu 和其他 Linux | [全新安装](isolated-ai-desktop/references/install.md) | QEMU，有权限时使用 KVM |
| Apple Silicon Mac | [全新安装](isolated-ai-desktop/references/mac.md) | UTM |

Windows 与 Linux 不需要 Mac。已有 ARM64 UTM 磁盘的用户也可选择[迁移副本](isolated-ai-desktop/references/portable.md)。

## 下载 0.2.0 Beta 1

[Windows x64](https://github.com/zcxixixi/desktop-kit/releases/download/v0.2.0-beta.1/desktop-kit-Windows-x64.zip) · [Linux x64](https://github.com/zcxixixi/desktop-kit/releases/download/v0.2.0-beta.1/desktop-kit-Linux-x64.zip) · [校验文件与版本说明](https://github.com/zcxixixi/desktop-kit/releases/tag/v0.2.0-beta.1)

[Windows Server 2025 和 Ubuntu 24.04 x64 验收通过](https://github.com/zcxixixi/desktop-kit/actions/runs/52937317957)。测试涵盖官方镜像安装、离线冷启动、图形服务检查、网关重启及断网状态下的配置写入。Windows 程序未签名。尚未实测 Windows 10/11、其他 Linux 发行版和 ARM64 独立安装。

## 快速开始

Windows 和 Linux 用户安装 [QEMU](https://www.qemu.org/download/) 后，运行对应的桌面安装器。也可在安装 [uv](https://docs.astral.sh/uv/) 后直接运行源码。

```sh
cd isolated-ai-desktop
uv run --python 3.12 --with-requirements requirements.txt scripts/kit.py
```

首次运行按提示确认临时联网下载。完成后用同一条命令启动桌面，默认离线。联网需要用户另行提供个人配置并主动选择联网启动。

## 桌面里有什么

| 层次 | 配置 | 使用体验 |
| --- | --- | --- |
| 桌面 | Debian、Xfce、Firefox ESR、IBus | 独立的浏览器资料和输入环境，应用按需安装 |
| 文件与外设 | 默认关闭共享目录、USB 转发和跨系统剪贴板 | 宿主机上的个人文件和剪贴板内容不会通过这些通道自动带入 |
| 网络 | 独立 OpenWrt 网关，桌面仅接入私网 | 无需修改 宿主机全局代理 |
| 恢复 | Mac 离线快照、QEMU 磁盘分层 | 可核对配置并在备份工作文件后回到初始状态 |

## 怎样联网

安装完成后移除临时网卡，先保存离线环境。用户确认接网后，桌面通过私网连接网关，由桌面发起 WireGuard 隧道。

```text
Debian 桌面 → 独立私网 → OpenWrt 网关 → 指定的 WireGuard 端点 → 互联网
```

网关只允许桌面向指定端点转发流量。桌面应用的 IPv4 流量和 DNS 查询走隧道。隧道中断时，默认规则阻止应用改走普通直连。验收时分别检查握手、出口地址、域名解析和断线表现。

## 操控与延迟

阅读长文档时，手指轻推、斜向移动或突然反向，页面能否跟上动作，取决于细微的滚动输入能否保留下来。我们针对这个问题试验了双轴独立处理，分别传递横向和纵向位移。

离线测试中，252 条合成滚动样本的方向和幅度均与输入一致。基础组和斜向组的测试串口往返中位数分别为 3.03 ms 和 3.15 ms。计时范围仅覆盖测试串口，实际触控板到屏幕的响应时间仍需实机测量。滚动原型独立验证，本版安装包未集成。

## 开发与验收

Windows 和 Linux 的独立安装器处于测试阶段。自动化构建与实测记录见 [GitHub Actions](https://github.com/zcxixixi/desktop-kit/actions/workflows/portable.yml)。不同 Linux 发行版、ARM64 主机、硬件加速和真实线路需分别验收。

在 isolated-ai-desktop 目录执行 `python3 -B scripts/selftest.py` 和 `python3 -B scripts/portable_test.py` 可检查配置规则。Mac 版另有[验收与恢复](isolated-ai-desktop/references/verify.md)及[网络接入](isolated-ai-desktop/references/connection.md)说明。

## 数据范围

仓库只保存通用源码、模板和操作说明。镜像、设备状态、凭据、网络配置文件和验收报告保存在仓库外。新增文件需逐项审查后更新白名单。推送前运行 `gitleaks git --redact .` 检查提交历史。

## 开源许可

本仓库原创脚本和文档采用 [MIT 许可证](LICENSE)。UTM、Debian、OpenWrt、WireGuard 和可选应用由各自项目提供，遵循各自的许可条款。仓库不分发系统镜像、第三方安装包或网络服务凭据。

目前已通过 31 项离线检查，首次接网流程仍待真实线路联调。
