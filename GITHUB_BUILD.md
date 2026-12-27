# 在 GitHub 上构建 12GB+256GB 版（macOS 27.3 / 26C5035r）

本仓库 = 上游 `UniXNU/UniXNU-iceland` 最新 `main` + 12GB+256GB 机型改动。
云端构建入口：`.github/workflows/macos-lab.yml`（macOS-26 runner）。

## 0. 先回答：需要准备"同版本号系统镜像包"吗？

| 输入 | 要不要你准备 | 说明 |
| --- | --- | --- |
| macOS 26C5035r IPSW | **不用** | `./unixnu fetch --os macos-27` 按 profile 里的 URL（`UniversalMac_27.3_26C5035r_Restore.ipsw`）从 Apple CDN 按需分段下载 |
| Android / ColorOS 系统镜像包（OTA 或全量包） | **不用**（除非你没有固件备份） | 构建不需要 Android 系统镜像；只需要下面这些闭源固件文件 |
| 你这台 12+256 机器的闭源固件 | **要** | 见下表；12+256 的 GPU 固件 hash 和 16+512 不同 |
| 私有固件仓库 + token | **要**（或自建） | workflow 从 `firmware_repo` 拉固件和 vendor DXE |
| 完整 SM8850 SoC feed | **要**（或自建） | `soc_repo` 必须含 `patches/xnu-12377/series`；本仓库配套的 `Lolip-Box/UniXNU-sm8850-common` 是从公开骨架重建的最小版，若你拿到原版请替换 |
| GitHub secrets | **要** | 见第 2 节 |

### 需要的固件文件（从你这台平板提取，不要进公开 Git）

按 `proprietary-files.txt`，构建实际用到的：

- GPU（`ICELAND_GPU_FW_DIR`）：
  - `gen80200_gmu.bin`
  - `gen80200_sqe.fw`
  - `gen80200_aqe.fw`
  - `gen80200_zap.mbn`
- 触控：`FW_NT36536_HUAXING.img`
- vendor DXE（UEFI 的 `Binaries/iceland/`，如 `QcomPkg/Drivers/UFSDxe` 等，来自原厂固件包/备份）

提取方式（任选其一）：
1. 设备已有 root：`adb shell` 下直接 `dd`/`cp` 出 `/vendor/firmware/gen80200_*`、`/vendor/firmware/FW_NT36536_HUAXING.img`；
2. 有 ColorOS 全量包/OTA：解 `payload.bin`，从 `vendor` 分区提取 `firmware/` 与 `firmware_mnt/image/` 下对应文件；
3. 已有固件备份包（如 `opd2513-backup.tar`）：直接取上述文件。

> 版本号不需要和 Android 系统版本一致；关键是**你这台 12+256 机器**的实际固件内容。
> 本仓库 `package/build-iceland-adreno840.py` 默认按 12+256 的 hash 校验；若你的固件不同，
> workflow 输入 `allow_fw_mismatch`（默认 true）会接受并在日志里打印实际 SHA-256。

## 1. 仓库 / 分支

- 构建基线：`UniXNU/UniXNU-iceland` `main`（2026-12-22，含 ACM / camera / DP / video / sleep / SysCfg）
- 12+256 改动：
  - `board.toml`：`first_lba=39833595`、`last_lba=61853690`、`dram_size=0x240000000`、`data_gib=64`
  - `dts/iceland.dts`：`memory@8c0000000` = `0x8c0000000 + 9 GiB`
  - `patches/xnu-12377/iceland-board-ufs-pac.patch`：`OPD_UNIXNU_FIRST_LBA/LAST_LBA`
  - `package/IcelandSourceStorage.cpp`：`kDataOverlayReserve = 64 GiB + 64 MiB`
  - `package/build-iceland-adreno840.py`：12+256 GPU 固件 hash（可用 `ICELAND_ALLOW_FW_MISMATCH=1` 放宽）
  - `README.md` / `AGENTS.md` / `porting.toml`：12+256 描述与记录

## 2. 需要配置的 GitHub secrets

| Secret | 必填 | 说明 |
| --- | --- | --- |
| `UNIXNU_LAB_PASSWORD` | 是 | macOS 初始管理员（`unixnu`）密码，用于生成 Data seed |
| `FIRMWARE_TOKEN` | 是 | 对 `firmware_repo` 有读权限的 token（repo scope） |
| `UNIXNU_UNIQUE_CHIP_ID` | 否 | 平台种子（8 位十六进制），不填则用 `00000001` |
| `SOC_FEED_TOKEN` | 视情况 | `soc_repo` 为私有仓库时的只读 token |

## 3. 推送并触发构建

```sh
# 安装 git 后，在仓库目录执行
git init -b main
git add .
git commit -m "iceland 12GB+256GB: rebase onto latest upstream + cloud build"
git remote add origin https://github.com/<你的账号>/UniXNU-iceland-12g.git
git push -u origin main
```

没有 git 时可用 `publish_and_build.py`（见下）通过 GitHub API 创建仓库并提交全部文件。

然后在 GitHub：
1. 仓库 Settings → Secrets and variables → Actions，添加上表 secrets；
2. Actions → **iceland 12GB+256GB macOS lab** → **Run workflow**；
3. 可按需改 inputs：`core_ref`（默认 `46e7331…`，fork 验证过补丁可应用）、`nativemetal_ref`、`soc_repo`/`soc_ref`、`uefi_repo`/`uefi_ref`、`firmware_repo`/`firmware_ref`、`root_storage`、`allow_fw_mismatch`；
4. 产物：
   - `iceland-12g-macos-27`：`boot.img`、`payload.img`、`kernel.macho`、`data.dbr`、`userdata-root.img.zst`
   - `iceland-uefi-fd`：`SILICIUM_UEFI.fd`、`boot.json` 等小文件

## 4. 用 API 推送（无 git 时）

```sh
# PowerShell / bash 均可，先设置环境变量
$env:GITHUB_TOKEN = "ghp_xxx"        # repo + workflow 权限
$env:GITHUB_OWNER = "你的账号"
python publish_and_build.py --repo UniXNU-iceland-12g --dispatch
```

脚本会：
1. 创建（或复用）仓库；
2. 用 Git Data API 提交当前目录全部文件到 `main`；
3. 若 secrets 已在网页配置，可用 `--dispatch` 触发 workflow。

## 5. 常见失败与处理

- `soc_repo` 404 / `patches/xnu-12377/series` 缺失：默认指向 `Lolip-Box/UniXNU-sm8850-common`（从公开骨架重建的最小 feed，含 `patches/xnu-12377/series`、`configs/sm8850.config`、`dts/sm8850.dtsi`）。若你有原版 `UniXNU-sm8850-common`，用 `--input soc_repo=你/UniXNU-sm8850-common` 替换；私有仓库再配 `SOC_FEED_TOKEN`。
- `firmware_repo` 404：默认的 `Lolip-Box/opd2513-firmware` 需要你先创建并上传固件（见第 0 节），配 `FIRMWARE_TOKEN`（repo 权限的 PAT）。
- 补丁 / prelink 报错：`core_ref` 默认 `46e733132a52…`（12+256 fork 验证过补丁可应用）。若 core 已更新，可试着改 `core_ref` 为更新的 commit，但 `iceland-4k-39bit-va.patch` 曾在新 core 的 `pmap.c` 上冲突，失败就回到默认。
- GPU 固件 hash 不符：`allow_fw_mismatch=true`（默认）会接受并打印实际 SHA-256；确认后把 hash 写进 `package/build-iceland-adreno840.py` 的 `EXPECTED_FIRMWARE`。
- 存储卷只读：检查设备 GPT 是否与 `board.toml` 的 `first_lba/last_lba` 一致（84 GiB，LBA `39833595..61853690`）。

## 6. 本地刷机前注意

- 分区必须是 plan-B：`unixnu` = LBA `39833595..61853690`（84 GiB），Android userdata 135 GiB；与 `board.toml`、XNU 补丁里的常量一致，否则 `opd_verify_gpt_locked()` 失败、Data 变只读。
- OnePlus ABL 在 `fastboot boot` 时会替换 ramdisk 字段（见上游 issue #3）；必要时用 kernel 字段内嵌 payload 的方式。
- 12+256 实机验证尚未归档（fork 的 `device-evidence/` 未入库），首次启动请保留 `rawdump` 日志并准备回 Android `_b`。
