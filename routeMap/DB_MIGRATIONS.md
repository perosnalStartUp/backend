# 数据库迁移工作流

Date: 2026-07-01

## 目标

本仓库使用 Alembic 管理 PostgreSQL schema。开发时 schema 变化必须生成 migration 文件并提交到 git；部署到 EC2 后，GitHub Actions 会执行 `alembic upgrade head`，让远端数据库 schema 跟随代码版本变化。

## 本地开发

当前本机存在 Conda 环境：

```bash
conda activate appDev
python --version  # 3.11.14
```

首次安装依赖：

```bash
pip install -e ".[dev]"
```

本地 `.env` 至少需要：

```bash
DATABASE_URL=postgresql+asyncpg://user:password@host:5432/database
```

生成迁移：

```bash
set -a && source .env && set +a
scripts/new_migration.sh "describe schema change"
```

应用迁移：

```bash
set -a && source .env && set +a
scripts/migrate.sh
```

## 开发规则

- ORM model 必须继承 `app.db.base.Base`。
- 新增 model 文件后，要在 `app/db/models/__init__.py` import 一次，否则 Alembic autogenerate 发现不了。
- 每次 schema 改动都提交 `alembic/versions/*.py`，不要只提交 model 改动。
- 不要在 migration 文件里写真实密钥、真实生产连接串或用户数据。
- 生产部署只执行 `upgrade`，不要在自动化部署里执行 `downgrade`。

## GitHub Actions 与云数据库迁移

旧的单机 SSH 部署已经被无秘密 AMI + Launch Template + ASG Instance Refresh 取代。最终架构记录在：

```text
routeMap/AMI_ASG_DEPLOYMENT.md
```

PR workflow 仍然会对一次性 PostgreSQL 执行 `scripts/migrate.sh`，用于证明 migration 能从空数据库升级成功。

真实 dev/cloud 数据库迁移必须作为发布操作只执行一次，不能让 ASG 中的每台 replacement EC2 并发执行 `alembic upgrade head`。独立 Terraform/user-data 实现需要提供专用 migration runner 或等价的 single-execution 机制。该执行机制接入前，当前 AMI workflow 不会猜测数据库网络或凭据来源。

滚动更新期间新旧应用会同时运行，因此 schema migration 必须保持向后兼容。删除列、重命名等破坏性变化应拆分到后续发布。

## 当前状态

当前 Alembic baseline 已改为 final MVP schema：

```text
alembic/versions/20260701_0001_final_mvp_schema.py
```

这份 migration 与 `app/migrition/DB_design/sql/*.sql` 的最终 10-table schema 对齐：

```text
user_profiles
workspaces
voice_lora_sets
models
loras
source_file_lists
source_files
training_jobs
chats
messages
```

旧的 `profiles` / `projects` / `base_models` / `style_profiles` / `outputs` 方向的 migration
已经不再是当前 schema 来源。

当前开发数据库已经存在 final SQL tables，因此本地对齐方式是：

```bash
set -a && source .env && set +a
alembic stamp head
```

这只写入 `alembic_version=20260701_0001`，不会重复创建表。新环境或空数据库则正常执行：

```bash
set -a && source .env && set +a
scripts/migrate.sh
```

后续 schema 改动应在这个 baseline 之上通过 `scripts/new_migration.sh` 生成新的 revision。
