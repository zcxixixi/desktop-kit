# 在 Windows 或 Linux 上独立安装

安装程序从 Debian 和 OpenWrt 官方站点下载对应架构的镜像，检查固定版本和摘要，在当前用户目录创建两台虚拟机。全程不需要 Mac、UTM 文件或远程主机。

## 准备

建议至少 8 GiB 内存，预留 15 GiB 以上空间。桌面系统盘按需增长至 20 GiB，工作文件需另外预留空间。确认主机支持虚拟化，选用包含图形界面、系统模拟器和 qemu-img 的 [QEMU 发行包](https://www.qemu.org/download/)。

- **Windows x64**　将 QEMU 安装在默认目录或加入 PATH。可在系统可选功能中启用 [Windows 虚拟机监控程序平台](https://www.qemu.org/docs/master/system/whpx.html) 以使用硬件加速。安装器不会自行更改系统功能。
- **Ubuntu / Debian x86_64**　执行 `sudo apt install qemu-system-x86 qemu-system-gui qemu-utils`。有权读写 /dev/kvm 时使用 KVM。
- **其他 Linux**　从本机软件源安装 qemu-system-x86_64、qemu-img 及 GTK 或 SDL 显示后端。ARM64 Linux 需要 qemu-system-aarch64 和 AArch64 UEFI 固件。不同发行版的包名不同。

桌面使用 2 核、4096 MiB，网关使用 1 核、1024 MiB。缺少硬件加速时，软件模拟可能很慢。首次安装需要联网下载应用，只有网关和桌面完成配置后才适合存放工作资料。

## 启动安装器

使用与系统匹配的 desktop-kit 程序。Windows 在 PowerShell 中运行 `.\desktop-kit.exe`，Linux 先执行 `chmod +x desktop-kit` 再运行 `./desktop-kit`。按提示允许临时下载。再次打开可选择离线启动、联网启动、配置网络或离线检查。

也可直接从源码运行。安装 [uv](https://docs.astral.sh/uv/) 后进入 isolated-ai-desktop 目录，执行以下命令。uv 会管理 Python 和依赖。

```sh
uv run --python 3.12 --with-requirements requirements.txt scripts/kit.py
```

默认中文 Xfce、Firefox ESR、IBus 和 UTC。要更换语言、时区或可选应用，可用下列命令。Windows 将 ./desktop-kit 换成 .\desktop-kit.exe。源码用户将它换成上述 uv 命令。

```sh
./desktop-kit doctor
./desktop-kit install --allow-install-network --locale zh_CN.UTF-8 --timezone Asia/Shanghai --app browser
./desktop-kit start
```

按实际情况设置时区。可选参数包括 `--locale en_US.UTF-8`、`--mirror ustc` 和 `--app claude`。第三方应用受其软件源、系统架构和服务条款限制。

## 登录与维护

登录名为 desk。首次密码保存在本机部署目录的 desktop.pass，网关凭据在 gateway.pass。改密后同步妥善保管，接网时需读取网关凭据。不要把该目录放入同步盘、共享目录或仓库。

| 主机 | 默认部署目录 |
| --- | --- |
| Windows | %LOCALAPPDATA%\\DesktopKit |
| Linux | ~/.local/share/DesktopKit |

安装器保留初始 Debian 磁盘和 OpenWrt 网关。后续工作写入独立磁盘层，所有磁盘文件必须一起保留。退出时在虚拟机内正常关机。备份前先关机，再复制完整部署目录。安装中断时先检查报错和本机 setup.log，日志可能包含设备信息。用 `--home 新目录` 放在子命令前可另建实例，后续启动也要指定同一目录。

## 选择接网

默认离线。需要联网时，准备由网络管理员单独分配的 [WireGuard 配置](connection.md)，Linux 文件权限设为 600。先关机，再运行以下命令。

```sh
./desktop-kit connect /private/device.conf
./desktop-kit start --online
```

配置阶段在离线副本中检查隧道参数并限制网关转发。联网启动时虚拟机之间使用临时的本机回环端口，限可信单用户环境。只有网关获得 QEMU 用户模式 NAT。与 UTM 的宿主隔离机制不同，使用前检查宿主可达性、实际出口、DNS、握手和断线保护。普通 start 不添加任何网卡。关机后运行 verify 可复查离线桌面。程序不提供网络服务或账号。

## 验收边界

自动检查包括实际启动、原始镜像摘要、离线网卡、桌面登录服务、Xorg、Firefox、Xfce 和防火墙。桌面操作手感、可选应用登录、真实线路和不同硬件加速组合仍需在目标机验收。已有 UTM 包的迁移方式单独记录在[副本指南](portable.md)。
