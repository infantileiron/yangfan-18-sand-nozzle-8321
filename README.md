# 流屿沙绘·落砂喷嘴工况归并

按稳定落砂轨迹建立可共用的工况，挑选每个系列的保留标样。

## 业务背景

流屿沙绘道具组，5 人，为桌面沙绘台设计可更换落砂嘴。

制作者按编号把试验线逐张摆开。宽度相近的喷嘴常被归为同等工况，再逐支验证换嘴后的轨迹。

- 粗细、断点、偏移和落料量须综合评估。
- 窄线试样密集，粗线变化较大，单一近邻半径容易拆错组。
- 同一喷嘴偶发堵塞时，单条极端轨迹不能代表整支喷嘴。

- 上游输入为每次在固定台速和同一粒径条件下测出的平均线宽、断线率、侧偏及 10 秒落砂重量。
- 下游交付为道具组按代表试带归并同工况喷嘴，轨迹失稳的喷嘴单独清嘴复跑。

## 算法与数据口径

**整组留验盲验的稳健 OPTICS 密度聚类与代表试带**

归并建议必须先过盲验：每支喷嘴轮流整体留验，同一喷嘴的试带整组不参与建模；线宽、断线率、侧偏和重量的四分位距缩放、OPTICS 聚类与标样（medoid）只在**其余喷嘴**的试带上拟合，再用这套未见过该喷嘴的口径对留验试带逐张判工况。缩放排除四分位距为零的指标，OPTICS 以 xi 从可达距离的斜率提取工况，设最大邻域距离 1.2、最少 6 近邻和 12 条每簇。

每支喷嘴都给出明确结论，只可能是以下两种之一：

- **盲验通过（validated）**：留验试带不少于 3 条、训练侧能重建其所属工况，且所有留验试带一致落入同一非噪声工况，可按该工况归并。
- **留待复跑（rerun）**：找不到可信工况（`training_unavailable`）、留验试带不足 3 条（`insufficient_trials`）、落入噪声或超出最大邻域（`held_out_noise`）、分散到多个工况（`split_conditions`），或最近与次近工况距离落入 15% 裕量、两个工况都说得通（`ambiguous_conditions`）。

判定口径集中在 `backend/src/business/rules.py`，并对规范化规则内容取 SHA-256 生成 `rules_version`。盲验证据、断点和签审记录都带规则版本：**规则更新后旧的放行结果失效**，归并建议只有拿到当前规则下的盲验证据才能签入交接单。计算中断后，在同一 `rules_version`、xi 与输入校验和下只补算未完成的喷嘴，已判完的喷嘴不重算；任一前提变化则从头盲验。

种子文件名为 `流屿_粗细试带_2026-11-25.csv`。CSV 按下表顺序提供字段，最多 5,000 行。样本编号在同一数据版本内唯一。服务用规范化行内容的 SHA-256 对导入去重并保留实际计算所用的输入版本。

| 列 | 用途 | 类型 | 范围或选项 |
|---|---|---|---|
| `sample_id` | 试带编号 | text | 见业务口径 |
| `nozzle` | 喷嘴编号 | text | 见业务口径 |
| `table_speed` | 移动台速度（mm/s） | number | 1 至 100 |
| `mesh` | 落砂目数 | number | 20 至 400 |
| `line_mm` | 平均线宽（mm） | number | 0.1 至 25 |
| `skip_pct` | 断线率（%） | number | 0 至 100 |
| `offset_mm` | 最大侧偏（mm） | number | 0 至 30 |
| `mass_g` | 10 秒落砂（g） | number | 0 至 200 |

计算参数为 **可达距离最小斜率 xi**，取值 0.03 至 0.3，默认 0.08。在 `POST /api/runs` 的 JSON 中使用 `parameter` 字段传入。

## 一次当班交接

1. 08:40 工位交来流屿_粗细试带_2026-11-25.csv。
2. 08:50 确认 6 支喷嘴在同一 14 mm/s 台速和 100 目材料下的 63 条试带。
3. 09:05 用 xi 0.08 提取轨迹工况。
4. 09:10 逐支喷嘴整组留验盲验，缩放、聚类与标样只用其余喷嘴的试带拟合。
5. 09:20 单独打开 LY-N06-R03，核对粗线高断线率及噪声标记。
6. 09:35 输出喷嘴归并建议；该批每个工况仅两支喷嘴，留一即不足 12 条/簇，六支均判“找不到可信工况”，连同 LY-N06 的堵塞噪声一起留待复跑（hold）。
7. 10:10 复核员按当前 `rules_version` 下的盲验证据签审：通过者才进交接单，复跑者清嘴重测后重跑。

> 演示数据每个工况只有两支喷嘴，整组留验后训练侧剩 10 条、达不到 12 条/簇的最小工况规模，因此盲验结论是六支全部留待复跑——这是规则的保守结果而非缺陷。每个工况有三支及以上同工况喷嘴时，干净喷嘴可正常取得 `validated` 并签入交接单（见 `backend/tests` 中的合成数据用例）。

## 快速启动

在本项目根目录执行。复制示例环境前先检查是否已有 `.env`。示例中的连接口令供本机演示，部署时为每个项目设置独立的 JWT 密钥和数据库口令。

```sh
test -e .env || cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:19457/healthz
```

API 使用 `http://127.0.0.1:19457`，接口定义为 `/openapi.json`。数据库端口为 `127.0.0.1:17957`。Nginx 网关、FastAPI、Python worker、MySQL 8.0 和 Redis 组成完整服务。数据库、队列缓存和 CSV 文件使用各自的命名卷。

| 演示账号 | 权限 |
|---|---|
| `analyst@demo.local` | 读取，导入 CSV，提交计算 |
| `reviewer@demo.local` | 读取，签发或暂缓交接 |
| `viewer@demo.local` | 只读，下载结果和已签发的交接单 |

演示账号共用密码 `Yangfan-demo-2026`。关闭自动初始化可设 `SEED_DEMO=false`，也可以执行上述 seed 命令手动初始化。已有数据和账号保留原有内容。

## API 流程

| 操作 | 接口 | 要点 |
|---|---|---|
| 获取 JWT | `POST /api/auth/login` | JSON 包含 `email` 和 `password`。后续请求传 `Authorization: Bearer <token>` |
| 查看数据 | `GET /api/datasets` | 返回数据版本与校验和。附加 `/{dataset_id}/csv` 下载有效 CSV 样板 |
| 导入数据 | `POST /api/datasets` | JSON 包含 `name` 与完整 CSV 字符串 `csv` |
| 创建计算 | `POST /api/runs` | JSON 包含 `dataset_id`、`label`、`parameter`，返回计算 ID |
| 取结果 | `GET /api/runs/{run_id}` | 等待 `succeeded` 或 `failed`，完成后附加 `/csv` 下载结果 |
| 查业务交接建议 | `GET /api/domain/nozzle-consolidation/{run_id}` | 返回每支喷嘴的盲验证据、复跑原因、规则版本与是否为当前规则 |
| 签审 | `POST /api/runs/{run_id}/review` | JSON 包含 `decision`、`samples`、`note`；approve 受盲验门禁拦截，hold 不受限 |
| 下载交接单 | `GET /api/runs/{run_id}/handoff.csv` | 当前规则下签发后可下载，含规则版本、选中样本与交接记录 |
| 查审计 | `GET /api/audit` | 最近 100 条业务变更 |

可用 Python 标准库解析登录返回的 JWT：

```sh
API=http://127.0.0.1:19457
TOKEN=$(curl -fsS "$API/api/auth/login" -H 'Content-Type: application/json' \
  -d '{"email":"analyst@demo.local","password":"Yangfan-demo-2026"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -fsS "$API/api/datasets" -H "Authorization: Bearer $TOKEN"
```

## 开发与运行

- `backend/src/business` 实现本项目的输入、算法和业务交接：`rules.py` 集中判定口径并生成规则版本，`validation.py` 实现同喷嘴整组留验盲验，`pipeline.py` 负责可中断续跑，`gate.py` 是签审门禁；另有 `algorithm.py`、`density.py`、`tracks.py`、`worklist.py`、`demo.py`、`profile.py`、`routes.py`。
- `backend/src/routes`、`controllers`、`services` 处理 HTTP、数据版本、异步执行（含每喷嘴一次的断点落库）、签审、导出和审计。
- `backend/src/models`、`schemas` 定义持久化和接口数据。角色 `analyst/reviewer/viewer`、任务状态 `queued/running/succeeded/failed`、决定 `approve/hold` 定义在 `backend/src/constants/workflow.py`，被路由、worker、请求模型和数据模型使用。
- `backend/migrations/bootstrap.py` 初始化数据库表并对旧数据卷幂等补齐 `runs.checkpoint`、`reviews.rules_version` 两列。修改代码后可执行 `docker compose up -d --build --wait` 重新装载。
- 本地测试（无需 Docker，使用内存 SQLite 与桩 Redis）：在 `backend` 目录执行 `python3 -m pytest tests/`，覆盖全部盲验复跑原因、断点续跑/规则失效、签审门禁与旧卷迁移。
- 本地开发可以先用 Compose 单独启动 `db` 和 `redis`，再在 `backend` 中按 `requirements.txt` 安装 Python 3.11 依赖。通过 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`JWT_ISSUER` 和可写的 `ARTIFACTS_DIR` 配置进程，运行 `uvicorn src.main:app --port 8000` 与 `python -m src.worker`。开发机的 Redis 可使用本地实例或为容器配置临时回环端口。
- `docker compose down` 停止本项目服务并保留数据卷。需要清空模拟数据时手动执行 `docker compose down -v --remove-orphans`。
- 业务示例均为模拟数据。模型输出供交接与现场复核。项目授权沿用工作区及交付方约定。

[验收记录](../../test-artifacts/yangfan-18-sand-nozzle/TESTING.md)
