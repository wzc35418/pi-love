# 交织

> 让价值观先相遇，让关系自己生长。

> 作品名为 **交织**；GitHub 仓库、代码包名、环境变量与运行命令沿用 `pi-love`。

交织是一个以「我爱你」为主题的 1:1 连接产品：不以社会身份或金钱实力给人分类，也不以“匹配度”给人打分；以**价值观与精神契合**为基础，同时允许**兴趣、节奏、表达方式上的互补**，让关系在可解释的推荐、私聊与时间里慢慢发生。

1:1 私聊是连接的单元；但交织不是把每个人锁进唯一配对，而是让很多人的可能关系彼此交织。

[项目讲解 Deck](<pi-love-deck.html>)（13 页单文件 HTML，DBH 风格；←/→ 翻页，N 备注，F 全屏） · [鲸鱼对话交互演示](<pi-love-whale-demo.html>)（8 步主线，离线可播） · [快速开始](#快速开始) · [验证](#验证) · [文档](#文档)

| 主应用 | 算法调试台（管理员） |
| :---: | :---: |
| ![交织 主应用](docs/v1/screenshots/01-main-recommendations.png) | ![算法调试台](docs/v1/screenshots/04-lab-match.png) |

## 当前版本

**v1.1 本地可运行原型**：从问卷、推荐、私聊到关系动态的完整闭环，链路为 Starlette + SQLite + 静态 SPA + Python 算法参考实现；无需构建，默认不依赖外部服务。

- 首轮 11 题、41 维注册表；缺失维度不当作 0，也不当作相似。
- 推荐只展示顺序、公开摘要与共同/互补理由；不展示分数、答案或内部特征。
- 结算窗口为 `T−7…T−1`；管理端可触发结算与时间旅行。淡化只作用于会话列表卡片的排序和透明度，聊天气泡不变。
- 好友置顶不淡化；支持隐藏 / 结束 / 恢复、屏蔽 / 举报；账号级匹配开关默认开启。
- 管理员宽屏算法调试台 `/lab.html`：画像、匹配、会话动态、只读抽取预览与参数。
- 可选 AI 模拟角色「鲸鱼」：在「我的」配置 DeepSeek API Key 后启用，用于对话体验演示，不参与匹配评分。

> v1.1 是本地原型，不是生产系统；与生产蓝图的偏差见[已知边界与未验证项](#已知边界与未验证项)。

## 快速开始

要求：Python 3.12+（依赖见 [requirements.txt](<requirements.txt>)）；Node.js 仅用于前端自测。

```powershell
python -m pip install -r requirements.txt
python v1/run.py
# 主应用：http://127.0.0.1:8000/
# 算法调试台：http://127.0.0.1:8000/lab.html
```

- 点「林夏」一键演示登录；演示账号统一密码为 `pilove-demo-2026`（仅用于本地演示，生产前必须移除/限制演示登录）。
- Windows 也可双击 `start-v1.bat` 启动，`start-lab.bat` 打开算法调试台。
- 首次启动自动建库、seed 10 个演示账号并执行一次初始结算；管理页可重置演示数据。
- 更多页面、演示路径、环境变量与接口说明见 [v1 运行说明](<v1/README.md>)。

## 设计原则

- **底线是硬门控**：屏蔽 / 举报、安全限制、严重冲突、明确关系预期冲突、价值观红线、可见性排除；命中任意一条即退出推荐，不进入加权求和。
- **相近与互补分开算**：`C` 只看 values / traits 的置信度加权相近度；`K` 只在 interests / style 计算，且仅在通过底线与 `C_V ≥ 0.55` 时有正贡献；差异先扣冲突，不自动等于互补。
- **排序可解释**：`S = π_u·C + (1−π_u)·K`；`π_u` 当前是用户明示倾向的先验，行为学习尚未启用。对外不返回 `S` / `C` / `K`。
- **关系可退可回**：淡化不删除；7 天窗口 + 存在感地板 + 新会话宽限期；好友置顶；重新互动可抬回 recency；系统不自动隐藏或删除关系。
- **同意是账号级开关**：默认开启、可随时关闭；关闭后停止更新自己的画像，已有派生保留；重新开启后的下一次结算补算窗口内消息；普通聊天照常。
- **AI 只做体验演示**：鲸鱼不参与匹配评分，也不能作为算法有效性的证据；人是否靠近，最终由用户自己决定。

## 验证

```powershell
# 独立验收（真实服务 + 临时 DB/端口；API e2e、红线、Lab 权限/只读、启动 smoke）
python scripts/verify_v1.py

# 前端 Node 自测
node v1/web/qa/selftest.js

# 后端自测 / 算法桥自测
python -m unittest discover -s v1/backend/tests -t .
python -m unittest discover -s v1/engine/tests -t .
```

最近一次本地结果（2026-12-27）：独立门禁 **40 tests + 21/21 live checks PASS**；模块自测 web 433 / backend 36 / engine 56。真实浏览器截图见 [docs/v1/screenshots/](<docs/v1/screenshots/>)。

## 已知边界与未验证项

- `C` / `K` / `π` 与默认参数是可配置的**启发式**，尚未做真实用户效度研究、对照实验或长期留存验证；推荐只表示排序依据，不是对两个人关系的判断。
- 关系动态中的 `A7` / `L7` 等行为信号依赖后续互动；v1 只使用结算快照，`π` 与 `g_d` 的在线学习未启用。
- AI 鲸鱼是演示 / 冷启动工具，不是匹配算法的证据；DeepSeek API Key 只保存在本机 SQLite。
- v1 与生产蓝图的偏差：HttpOnly Cookie 会话（非 JWT）、SQLite（非 PostgreSQL）、1.2s 轮询（非 WebSocket）、管理端触发的同步结算（非任务调度）、种子账号全部为 admin、默认开启演示登录。尚未做生产加固、多租户与安全审计。

## 目录

```text
pi-love/
├─ v1/                     # 可运行全栈：run.py、backend、engine、web、tests
├─ prototype/              # 早期可点击原型与算法参考实现（历史保留）
├─ docs/                   # 产品、契约、算法规格、Lab 与浏览器截图
├─ scripts/                # 独立验收与原型验证脚本
├─ pi-love-deck.html       # 项目讲解 Deck（单文件离线）
├─ pi-love-whale-demo.html # 鲸鱼对话交互演示（单文件离线）
├─ requirements.txt        # v1 运行依赖
├─ start-v1.bat / start-lab.bat
└─ AGENTS.md               # 协作约定
```

## 文档

- [v1 运行与演示](<v1/README.md>)
- [接口契约](<docs/v1/CONTRACT.md>)
- [算法调试台契约](<docs/v1/LAB.md>)
- [算法规格与参考实现说明](<docs/prototype/algorithm/algorithm-spec.md>)
- [项目讲解 Deck](<pi-love-deck.html>)
- [鲸鱼对话交互演示](<pi-love-whale-demo.html>)
