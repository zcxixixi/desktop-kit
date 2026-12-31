# Windows 和 Linux 本地运行

用 [QEMU](https://www.qemu.org/download/) 启动已配置好的 ARM64 桌面副本。这个模式适合把自己的环境迁到另一台电脑。每份副本独立保存文件，不同步会话。如需全新环境，请直接使用[独立安装器](install.md)。

## 先准备副本

1. 在原环境内正常关机，确认桌面和网关均已停止。保留备份，勿复制挂起中的机器。
2. 从 UTM 显示所在位置，将同组的 Desktop.utm 和 Gateway.utm 包完整复制到目标电脑的私人目录。保留各自的 config.plist 和 Data 目录结构。离线使用只需桌面。下面以 Lab01 为例。
3. 磁盘可能含登录会话、论文和设备密钥。用加密介质迁移，不要上传仓库、发送给其他人或在两台电脑同时启动同一组联网副本。独立设备请单独配置。

## 安装依赖

使用 Python 3.11 或更新版本和带图形窗口的 QEMU。以下命令都从 isolated-ai-desktop 目录运行。

**Windows PowerShell**　安装 [Windows 版 QEMU](https://www.qemu.org/download/#windows)，将安装目录加入当前会话的 PATH。下例假定已安装 Python 启动器。

```powershell
$env:Path = "C:\Program Files\qemu;$env:Path"
py -3 -B scripts/preflight.py
$desk = "D:\VMs\Lab01 Desktop.utm"
py -3 -B scripts/portable.py $desk --check
py -3 -B scripts/portable.py $desk
```

**Ubuntu 24.04**　其他发行版安装对应的 ARM 系统模拟器、图形后端、qemu-img 和 AArch64 UEFI 固件。

```sh
sudo apt install python3 qemu-system-arm qemu-system-gui qemu-utils qemu-efi-aarch64
python3 -B scripts/preflight.py
desk="$HOME/VMs/Lab01 Desktop.utm"
python3 -B scripts/portable.py "$desk" --check
python3 -B scripts/portable.py "$desk"
```

找不到固件时，在启动和检查命令末尾追加 `--bios "固件文件路径"` 指定 ARM64 非安全启动版固件。检查只读取配置和磁盘格式，不能验证系统能否引导。首次启动不接入网络。窗口中使用原桌面账号登录，结束时从桌面正常关机。

## 接入配对网关

仅在原环境已经接网验收、允许联网且原机已关闭时使用。先加上 `--check` 核对配对关系，确认后去掉它。

```powershell
py -3 -B scripts/portable.py $desk --online "D:\VMs\Lab01 Gateway.utm"
```

```sh
python3 -B scripts/portable.py "$desk" --online "$HOME/VMs/Lab01 Gateway.utm"
```

保留原网卡地址、磁盘、系统 UUID 和客体内的网络规则。桌面只连接本机回环上的 QEMU 网关，网关第二张网卡用 QEMU 用户模式 NAT。回环端口没有身份认证，仅在可信的单用户电脑使用。NAT 与 UTM 的宿主隔离机制不同，需单独核验宿主可达性。网关使用临时写层，退出后丢弃网关变更。桌面写入保留在副本上。

首次联网请核对网关转发、隧道握手、出口、DNS 及隧道断开后是否停止访问。异常时正常关机，回到离线模式排查。

## 兼容范围

- 默认桌面 2 核、4096 MiB，网关 1 核、1024 MiB。仅支持独立 raw 或 qcow2 系统盘与项目固定版本的网关内核。
- 使用 QEMU 本机窗口和虚拟键鼠。未迁移 UTM 的动态分辨率、共享剪贴板、固件变量和触控板试验功能。若原系统依赖专用启动项，需先确认具备标准 ARM64 UEFI 引导文件。
- ARM64 Linux 有可用 KVM 时使用硬件加速。x86 主机和 Windows 使用 TCG 模拟，运行速度取决于硬件和负载。
- 自动测试用空磁盘和暂停的虚拟 CPU 验证设备初始化与网络连接。完整系统登录、真实线路与交互延迟需要另行实机验收。
