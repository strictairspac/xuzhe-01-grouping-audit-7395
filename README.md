# 澄文博运·展品护箱费用核销

基础设施 / 数据库 · 多维 SQL 分组集与账单勾稽 · 小型纯后端服务

澄文博运的 8 人展运结算组负责馆际借展和撤展。上游交付出库护箱单与承运账单，结算组核对基础箱费和保全附加费，下游财务据差异单冻结或放行结算。原先靠多张透视表，容易把未标注保全类别当作汇总、漏掉只有账单的项目，以及在逐线路和逐类别对账时重复算合计。

## 模块

1. 出库护箱清册
2. 承运账单录入
3. 线路与分类核销
4. 差异交付单

## 核心机制

PostgreSQL 用 GROUPING SETS 一次计算明细、线路、类别和全批金额，用 GROUPING 位掩码区分真实空类别与汇总层。Python 核对整数分差额、单边记录及待补类。

金额为人民币分，按箱计基本费，保全费按每箱每满或不足 30 分钟进位，不含税。类别未知时暂计基本费且标记待补。

### 差异交付单

核销执行成功时，按「线路 + 保全类别」明细组的非零差额或待补类逐张出单，单号形如 `DS-<run_id>-NN`，出单时间取执行完成时间。财务按交账（account）分批取单：

- **开账** `POST /api/deliveries` 冻结「已出单且尚未签收」的差异单。成员以**出单时间**为准，与批次受理先后无关：取单期间照常核销，开账之后才出单的单据留到下次，哪怕它的批次受理得更早。已有未结账时直接沿用它，与并发开账共用同一进度。
- **取单** `POST /api/deliveries/{id}/batches` 派发下一批（`batch_seq` 递增）。上一批未签齐时**重发原批**（`resend: true`，同 `batch_seq`），不推进进度；并发取单与取单中断恢复都据此共用同一批次。
- **回执** `POST /api/deliveries/{id}/receipts` 逐张核对**单号与差额**。差额不符、未知单号、尚未派发（后来出的）单据一律拒收；重试旧回执幂等，不重复签收。
- 本次开账的单据全部签收后即置为**交账完成**（`completed: true`），并释放未结账席位；已完成账目不能再取新批。

状态全部落库，进程重启后照旧重发未签批次。下表为交付相关接口。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/deliveries` | 列出各次交账及进度 |
| POST | `/api/deliveries` | 开账，冻结待交差异单 |
| GET | `/api/deliveries/{id}` | 查看单次交账与全部单据 |
| POST | `/api/deliveries/{id}/batches` | 取下一批（未签齐则重发原批） |
| POST | `/api/deliveries/{id}/receipts` | 提交回执，逐张核对后签收 |


## 启动

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_demo
```

API 网关 `http://127.0.0.1:18470`。直接后端端口为 `19470`，数据库端口为 `17970`。
查看 `/health`、`/api/profile` 和 `/openapi.json`。各端口默认仅监听本地回环地址。

| 服务 | 职责 |
|---|---|
| gateway | NGINX API 反向代理 |
| backend | Python 3.11、FastAPI、Pydantic、SQLAlchemy |
| worker | SQL 持久队列、业务执行和运行证据 |
| db | PostgreSQL 16 / 输入、任务、证据和审计 |
| redis | Worker 心跳与依赖健康 |

## 演示权限

三个账户共用本地演示密码 `Xuzhe-lab-2026`。关闭 `SEED_DEMO` 后启动时跳过演示种子。
如需接入其他客户端，使用实际配置覆盖示例签名密钥及数据库口令。

| 账户 | 能力 |
|---|---|
| `viewer@demo.local` | 读取输入、任务和下载已完成证据 |
| `operator@demo.local` | 读取并提交输入和执行任务 |
| `admin@demo.local` | 以上权限及读取审计记录 |

## 业务交班剧本

1. 访问 `http://127.0.0.1:18470/health`，确认数据库与 worker 就绪。
2. POST `/api/auth/login` 取得操作员 JWT。随后的鉴权请求使用 `Authorization: Bearer <access_token>`。
3. GET `/api/batches` 获取交班样本 ID，再 GET `/api/batches/{id}` 读取输入和校验和。
4. POST `/api/batches` 保存这次交班快照，请求示例如下。
5. POST `/api/runs` 携带 `{"input_id":"<新批次 ID>"}` 创建后台执行。
6. GET `/api/runs/{id}` 直到状态为 `succeeded`，检查证据。
7. GET `/api/runs/{id}/export` 下载 JSON。管理员可以从 `/api/audit` 查到创建、排队和完成记录。

```json
{
  "label": "交班验证",
  "data": {
    "packages": [
      {
        "package_id": "BOX-GLASS-13",
        "route": "EAST",
        "care": "humidity",
        "crates": 2,
        "base_cents_per_crate": 1300,
        "controlled_minutes": 31
      },
      {
        "package_id": "BOX-INK-27",
        "route": "EAST",
        "care": "humidity",
        "crates": 1,
        "base_cents_per_crate": 600,
        "controlled_minutes": 30
      },
      {
        "package_id": "BOX-COIN-04",
        "route": "EAST",
        "care": null,
        "crates": 1,
        "base_cents_per_crate": 900,
        "controlled_minutes": 0
      },
      {
        "package_id": "BOX-BRONZE-11",
        "route": "WEST",
        "care": "shock",
        "crates": 1,
        "base_cents_per_crate": 1500,
        "controlled_minutes": 60
      }
    ],
    "invoice_lines": [
      {
        "line_id": "INV-041",
        "route": "EAST",
        "care": "humidity",
        "billed_cents": 4600
      },
      {
        "line_id": "INV-042",
        "route": "EAST",
        "care": null,
        "billed_cents": 900
      },
      {
        "line_id": "INV-043",
        "route": "SOUTH",
        "care": "dry",
        "billed_cents": 700
      }
    ]
  }
}
```

## 目录与配置

- `backend/src/domain/` 包含业务规格、输入、样本和机制实现。
- `backend/src/routes/`、`services/`、`repositories/` 对应接口、执行和存取。
- `backend/src/models.py` 定义用户、批次、任务、运行证据与审计表。
- `backend/src/constants.py` 和 OpenAPI 定义角色与运行状态。任务状态依次为 queued、running、succeeded 或 failed。
- `.env.example` 包含回环端口、数据库驱动、Redis 地址、JWT 与 seed 配置。
- 开发时可以用 `docker compose up -d --build backend worker` 单独迭代 Python 服务。BI 或其他下游可读取导出的 JSON。
- 停止并清除本次演示数据使用 `docker compose down -v --remove-orphans`。

## 许可证

本批项目使用 MIT License，见 LICENSE。
