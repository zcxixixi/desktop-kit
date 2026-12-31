# Desktop Kit · 独立工作环境

我们基于 UTM、Debian 和 OpenWrt 搭建了一套运行在 Mac、Windows 和 Linux 上的独立桌面。我们自研了部署脚本、网络接入流程和本地状态页，让每次安装都能从一套干净、可复查的配置开始。

**按平台开始**　[Mac 新装](isolated-ai-desktop/references/mac.md) · [Windows 和 Linux 运行已有虚拟机副本](isolated-ai-desktop/references/portable.md)

## 桌面里有什么

| 层次 | 配置 | 使用体验 |
| --- | --- | --- |
| 桌面 | Debian、Xfce、Firefox ESR、IBus | 独立的浏览器资料和输入环境，应用按需安装 |
| 文件与外设 | 默认关闭共享目录、USB 转发和跨系统剪贴板 | Mac 上的个人文件和剪贴板内容不会通过这些通道自动带入 |
| 网络 | 独立 OpenWrt 网关，桌面仅接入私网 | 无需修改 Mac 全局代理 |
| 恢复 | 离线快照、本地状态页 | 可核对配置并在备份工作文件后回到初始状态 |

## 怎样联网

安装完成后移除临时网卡，先保存离线环境。用户确认接网后，桌面通过私网连接网关，由桌面发起 WireGuard 隧道。

```text
Debian 桌面 → 独立私网 → OpenWrt 网关 → 指定的 WireGuard 端点 → 互联网
```

网关只允许桌面向指定端点转发流量。桌面应用的 IPv4 流量和 DNS 查询走隧道。隧道中断时，默认规则阻止应用改走普通直连。验收时分别检查握手、出口地址、域名解析和断线表现。

## 操控与延迟

阅读长文档时，手指轻推、斜向移动或突然反向，页面能否跟上动作，取决于细微的滚动输入能否保留下来。我们针对这个问题试验了双轴独立处理，分别传递横向和纵向位移。

离线测试中，252 条合成滚动样本的方向和幅度均与输入一致。基础组和斜向组的测试串口往返中位数分别为 3.03 ms 和 3.15 ms。计时范围仅覆盖测试串口，实际触控板到屏幕的响应时间仍需实机测量。滚动原型独立验证，本版安装包未集成。

## 版本

0.1.0-beta.3 · Mac 新装，Windows 与 Linux 支持本地副本试运行。安装前请核对系统版本、资源需求和依赖。

## 使用

完整保留 [isolated-ai-desktop](isolated-ai-desktop/SKILL.md) 目录结构。进入该目录后，先运行离线自检。

```sh
cd isolated-ai-desktop
python3 -B scripts/selftest.py
```

按需查阅 [安装](isolated-ai-desktop/references/mac.md)、[验收与恢复](isolated-ai-desktop/references/verify.md) 和 [网络接入](isolated-ai-desktop/references/connection.md)。自检不代表实机验收。

## 数据范围

仓库只保存通用源码、模板和操作说明。镜像、设备状态、凭据、网络配置文件和验收报告保存在仓库外。新增文件需逐项审查后更新白名单。推送前运行 `gitleaks git --redact .` 检查提交历史。

## 开源许可

本仓库原创脚本和文档采用 [MIT 许可证](LICENSE)。UTM、Debian、OpenWrt、WireGuard 和可选应用由各自项目提供，遵循各自的许可条款。仓库不分发系统镜像、第三方安装包或网络服务凭据。

目前已通过 31 项离线检查，首次接网流程仍待真实线路联调。
