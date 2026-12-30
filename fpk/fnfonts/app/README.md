# fnfonts · 文档字体

给飞牛自带「Office文档」应用（appname `trim.docs`，基于 ONLYOFFICE）加字体的图形化入口。

不是一套新的 ONLYOFFICE：它不跑容器、不占内存、不抢文件管理器的右键入口，只是把官方留出来的字体通道做成按钮。

## 为什么是这个形态

- 官方「Office文档」应用已经接在文件管理器里，账号、权限、fnID、分享都是现成的；另起一套 `onlyoffice/documentserver`（镜像 3.5 GB、常驻 1.5–2 GB 内存）会丢掉这些入口。
- 官方留了字体通道：字体放进宿主机目录 → 调应用自带的字体索引动作 → 重启相关服务。手做要记 5 条命令、赌系统版本没变。
- 这套本应用把它固化成页面：真源在存储空间、系统目录只做投送、每次动作前先探测能力、变了会明说而不是静默失败。

## 安装

```bash
fnpack build --nosign -d fpk/fnfonts
```

或直接 `pwsh -File build/build-fpk.ps1 -Version 0.2.0 -Platform all`，产物在 `dist/`。

应用中心手动安装 `dist/fnfonts-*-all.fpk`。前置条件：应用中心里已装官方「Office文档」应用。入口只对管理员可见（改字体等于改系统字体目录）。

## 页面能做什么

| 能力 | 说明 |
|---|---|
| 上传字体 | 拖拽或多选：`ttf / otf / tte / ote` 直接入库；`ttc / otc` 集合字体按字面自动拆成单款；`woff` 自动还原成 sfnt；`woff2` 拒收并说明原因。逐个上传并显示结果 |
| 上传即校验 | 扩展名白名单 + 文件头魔数 + 内置解析器读 `name`/`cmap` 表；转换后还要能重新打开、族名非空、字符映射非空才入库，坏字体当场拒收 |
| 读英文族名 | OnlyOffice 的字体下拉只认英文族名，列表直接给出可搜索的词 |
| 同族去重 | 上传时按字体自带族名与系统字体/已有字体比对，同族名默认跳过并在页面列出原因（FN_ALLOW_DUP=1 可覆盖） |
| 现有字体清单 | 只读列出 fontconfig 可见的系统字体与投送目录内容，带搜索，用来确认「这个字体到底有没有」 |
| 中文覆盖标记 | 每款字体标注是否覆盖中文，可按「只看中文 / 只看无中文」筛选；判断来自字体自己的字符映射表（已装字体）或 fontconfig 声明的语言（系统字体），不按文件名猜 |
| 字体样本预览 | 表里点「预览」即用该字体渲染「示例预览」里的文字（文字可改，浏览器记住），字体文件点开那一下才从本机取，不拖慢列表 |
| 删除 | 单删，删完提示重建 |
| 重建索引 | 调用 `/var/apps/<app>/cmd/main <动作>`，再 `systemctl restart trim-docs-*`，日志可查 |
| 重新投送 | 真源 → 投送目录的复制（不是软链，容器内看不到 `/vol1`） |
| 重新探测 | 重新识别应用目录、动作名、服务名；识别不到就红字告知 |

## 边界

- **只写自己的东西**：应用自己的 var 目录（状态与动作队列，`TRIM_PKGVAR`）、应用自己的 etc 目录（`fnfonts.conf`，`TRIM_PKGETC`）、`FN_FONT_DIR` 真源目录，以及投送目录里**由本应用投送过**的文件（有 `deployed.list` 清单）。
- **不改官方应用**：只调用它自带的 `cmd/main` 动作与 `systemctl restart`，不写 `/var/apps/trim.docs` 下任何文件。
- **卸载**：撤两个自有单元与投送字体；字体真源和配置保留。
- **页面不直接动系统**：只往应用 var 目录下的 `action/q` 写请求文件，真正的投送与调用由 root 侧 `fnfonts-action.path` → `fnfonts action-drain` 执行，动作名与参数都过白名单。

## 目录

```
src/bin/fnfonts            主控：探测 / 投送 / 重建 / 动作队列
src/etc/fnfonts.conf       配置模板（应用名、动作名、服务名、真源与投送目录都可覆盖）
src/bin/fnfontd.py         页面服务：状态 JSON、字体上传、动作请求
src/bin/fontconv.py        字体转换：集合字体拆字面、woff 还原、族名与中文识别
src/vendor/fontTools/      内置 fontTools（纯 Python，双架构通用，随包分发）
src/ui/index.html          页面
src/systemd/*.path|.service 动作队列单元
build/fpk-template/        manifest / config / wizard / cmd 模板
build/build-fpk.ps1        打包器（校验 gzip、checksum、载荷、LF、chmod 覆盖）
```

## 配置项

```
FN_APP_NAME=trim.docs          # 官方应用名
FN_APP_DIR=                    # 留空=自动 /var/apps/$FN_APP_NAME
FN_REBUILD_ACTION=             # 留空=从 cmd/main 无参输出里探测
FN_SERVICES="trim-docs-docservice trim-docs-fileconverter"
FN_FONT_DIR=                   # 安装时按 /vol1 自动落一版；原件归档在同级 original/
FN_DEPLOY_DIR=/usr/share/fonts/truetype/custom
FN_ALLOW_DUP=0                  # 1=允许同族覆盖（默认拦截）
```

## 访问方式

页面服务由应用自己的 `cmd/main` 拉起，按官方两种访问模型同时提供：

- **统一网关（默认入口）**：`gatewayPrefix = /app/fnfonts`、`gatewaySocket = app.sock`，桌面图标走 `/app/fnfonts`，登录态由 fnOS 网关校验后转发。
- **独立端口（自检入口）**：`127.0.0.1:8791`，只在应用中心「运行设置」里可见，用于本机 `curl` 排查（区分「网关没转发」还是「服务没起来」）。

路径不写死：运行目录、配置目录、数据目录分别取 `TRIM_APPDEST` / `TRIM_PKGETC` / `TRIM_PKGVAR`，systemd 单元在安装时按实际值生成。

## 排查
| 现象 | 处理 |
|---|---|
| 页面红字「没有找到可用的Office文档应用」 | 应用没装、或 appname 变了：改 `FN_APP_NAME` / `FN_APP_DIR`，点「重新探测」 |
| 应用升级后字体消失 | 索引被重置，字体文件还在：点「重建索引」 |
| 字体下拉里搜不到 | 用英文族名搜；`simsun.ttc` 搜 `SimSun` |
| 中文文档显示方框 | 系统缺中文字体，上传一份 Noto Sans CJK |
| 上传被拒 | 看页面「最近被跳过」里的原因：`woff2` 先导出成 ttf；「同族已存在」说明系统里已有同族同字重（`FN_ALLOW_DUP=1` 可覆盖）；「无法识别」多为内部结构损坏，换正规来源 |
| 重建后没变化 | 先 Ctrl+Shift+R；8.1.3 之前的版本还需清浏览器缓存 |
| 浏览器里正常、飞牛 App 内仍是旧字体 | App 内置浏览组件缓存了旧的字体清单，清浏览器缓存无效：手机「设置 → 应用管理 → 飞牛 → 存储 → 清除缓存」后重开文档（只清缓存，别清数据）；或直接用手机浏览器登录 fnOS 打开文档 |
| 预览还是默认字形 | 该文件是 `.ttc/.otc` 集合字体：点一次「重建索引」会自动拆成单款再投送，拆完即可预览 |
| 重建被杀 | 可用内存不足（ARM 4 GB 机型），先关别的应用再重建 |
| 拖多个文件后没反应、页面提示「队列里还有 N 个请求没被处理」 | 后台动作单元被打成 failed（一次拖太多、systemd 启动限速）：`systemctl reset-failed fnfonts-action.path fnfonts-action.service`，再 `systemctl start fnfonts-action.path`（0.2.5 起单元已取消限速，不会再有） |
| 字体已上传、也投送了，但编辑器字体菜单里没有 | 还没重建索引：点「重建索引」，页面会显示「还有 N 个字体待重建」 |

## LICENSE

自用项目，未指定许可证。

