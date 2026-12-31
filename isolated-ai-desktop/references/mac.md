# Apple Silicon Mac 安装

## 支持范围和输入

首个验证环境为 macOS 26.5.1、Apple Silicon、16 GiB 内存、UTM 5.0.9。预留至少 15 GiB 空间，桌面磁盘上限 20 GiB，快照另占空间。其他版本先核对兼容性，不承诺同样表现。

需要 [UTM 官网版](https://getutm.app/)、Python 3.12、OpenSSL 3、uv、macOS 自带 osascript、expect、hdiutil、curl。借助 Homebrew 已安装时，可在用户允许后用 `brew install --cask utm` 和 `brew install uv python@3.12 openssl@3` 补齐缺项。不要重装已有应用或修改全局 shell 配置。只在当前进程设置依赖路径。首次启动 Mac 可能询问自动化许可，由设备所有者核对。

以下在 Skill 根目录执行。代理选择一个未使用的英文代号，首字母为字母，总长 2 至 24，只用英文字母、数字、下划线、短横线。同一用户每一步必须使用相同代号和工作目录。示例 `Lab01` 可换。所有本地状态留在软件包之外。

```sh
umask 077
TAG=Lab01
W="$HOME/Library/Application Support/IsolatedDesktop/$TAG"
python3 -B scripts/preflight.py
```

未通过预检或当前非 Apple Silicon Mac 时停止安装。确认 UTM 资料库没有同名实例，`W` 不存在才执行下列新建流程。若存在，先核对 `desktop.json`、`gateway.json`、实际虚拟机和快照，按已有阶段继续。持久化记录和本地口令文件需要保留，不能跟随 Skill 更新被覆盖。

## 首次安装

```sh
mkdir -p "$W"
chmod 700 "$W"
open -g -a UTM
sh scripts/images.sh "$W"
python3 -B scripts/create.py "$W" "$TAG" desktop
python3 -B scripts/create.py "$W" "$TAG" gateway
```

使用 [Debian 13 ARM64 官方镜像](https://cloud.debian.org/images/cloud/trixie/) 和 [OpenWrt ARM64 官方镜像及配套内核](https://downloads.openwrt.org/releases/25.12.7/targets/armsr/armv8/)。只导入校验通过的版本。若原始文件不再提供，重新评估新版和校验值，不能跳过验证。超时先检查 UTM 列表、磁盘与导入进程，勿直接重试。`.pending` 表示未确定完成，只有确认没有已建实例、临时盘和创建任务后才处理标记。只用 UTM 官方接口，不单独运行 QEMULauncher。

安装时使用用户真实的 IANA 时区。示例从 Mac 读取，若无法识别，向用户核对。中文选 `zh_CN.UTF-8`，英文选 `en_US.UTF-8`。默认 Debian 官方源，用户认可的 Debian 签名镜像可选 `--mirror ustc`。应用选 `--app claude` 或明确选用仅 Firefox 的 `--app browser`。不要在 Claude 安装失败后偷偷改档。

```sh
ZONE=$(readlink /etc/localtime | sed 's|.*/zoneinfo/||')
uv run --no-project --python 3.12 --with pyfatfs==1.1.0 --with setuptools==80.10.2 python -B scripts/prepare.py "$W" --app claude --locale zh_CN.UTF-8 --timezone "$ZONE" --mirror debian --allow-install-network
python3 -B scripts/router.py "$W" setup
```

桌面系统 2 核 4 GiB。初始化时挂载独立 FAT16 NoCloud 盘，临时使用 UTM Shared 网络并开启宿主隔离。安装期间不要登录个人账号或导入线路。下载不是独立出口测试。OpenWrt 使用 1 核 1 GiB，两个独立 Host 私网，直接引导匹配的官方内核，避开部分机器上的固件菜单延迟。安装完成后网关正常关机并保存恢复点。

## 封存与交付

```sh
python3 -B scripts/desktop.py "$W" status
```

先等待 Guest Agent 就绪。状态出现 `installed` 且 `status: done` 才执行封存。等待时每隔约 20–40 秒检查一次，出现错误只看脱敏的失败阶段与软件包状态。不要重复创建、关闭签名检查或将安装失败的机器交付。未完成时请正常关机，防止安装网络留用。

```sh
python3 -B scripts/desktop.py "$W" seal
python3 -B scripts/desktop.py "$W" verify
python3 -B scripts/report.py "$W" "$W/first-check.html"
```

成功后桌面仅有系统盘、无网卡，禁用云初始化和 SSH，出站默认拒绝。桌面为 Xfce、Firefox ESR、IBus，可选 [Claude Desktop](https://support.claude.com/en/articles/10065433-install-claude-desktop) 和 [Claude Code](https://code.claude.com/docs/en/setup)。桌面登录名 `desk`，初始口令在 `$W/desktop.pass`。网关控制台用 `root` 和独立的 `$W/gateway.pass`，后者供后续本地代理管理网关。两份文件均为本机 0600 明文，用户应妥善保管，不发给网络管理员。桌面改密后旧的初始口令失效。

安装脚本默认关闭共享剪贴板、目录和 USB 转发。要开启桌面剪贴板，必须由设备所有者选择，按[运维说明](verify.md)处理。只在确认快照、冷启动和本地凭据可用后，才可清理这个用户工作目录下的镜像下载缓存，保留两份 JSON、管理凭据和验收报告。
