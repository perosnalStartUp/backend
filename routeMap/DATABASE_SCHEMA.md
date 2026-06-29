# Backend Database Schema

Date: 2026-06-18

## 1. 前端对齐结论

前端已基本完成，真实需要 backend 支撑的对象分成四组：

- `/app`: account settings、projects、chats、generation outputs。
- `/style`: base models、style profiles、style versions、source files、training jobs。
- auth: 当前前端保留 backend `/login` `/register`，也保留 Supabase 直连方案。
- durable training data: raw source files 不是最终资产，paired dataset 才是可跨 base model 重训的 durable asset。
- GPU training handoff: backend 要把 paired dataset 渲染成 base-model-specific training prompt/package，并上传给 GPU service。
- chat agent: 每个 chat 都有自己的 runtime agent prompt；chat 使用的 base model 必须和 style version 训练时的 base model 一致。

因此数据库按 Supabase Auth + app-owned business tables 设计：

- `profiles.id` 对应 Supabase `auth.users.id`。
- migration 不强制 FK 到 `auth.users`，避免本地普通 Postgres 无 `auth` schema 时无法开发。
- 业务表全部有 `user_id`，backend 必须用当前登录用户过滤。

## 2. Migration 状态

已落地：

- ORM models: `app/db/models/core.py`
- migration: `alembic/versions/20260618_0002_core_product_schema.py`

执行：

```bash
conda activate appDev
set -a && source .env && set +a
scripts/migrate.sh
```

## 3. 表分组

### 3.1 Account / Billing

`profiles`

- Supabase user 的 app profile。
- 字段：`id`, `email`, `display_name`, `avatar_url`, timestamps。

`subscription_plans`

- 对应前端 `free/light/heavy`。
- 当前 seed: `free` available, `light/heavy` disabled with `Coming soon`。

`user_subscriptions`

- 单用户当前 plan。
- 前端 `GET /account/settings` 可从这里组装 `currentPlan` 和 `plans`。

### 3.2 Model Catalog

`base_models`

- 统一 `/app` 和 `/style` 的模型目录。
- 当前 seed: `qwen7b-v1`, `qwen7b-v2`, `qwen8b-v1`。
- 为兼容当前 `/app` mock dropdown，也临时 seed `standard`, `creative`, `precise`，它们是 workspace preset aliases，`provider_model_id` 指向真实可服务模型。
- 前端 `/app` 现在 mock 的 `standard/creative/precise` 应后续替换为这个 catalog，避免两套模型语义。

### 3.3 Workspace

`projects`

- 对应前端 `Project`。
- 字段映射：`default_base_model_id -> baseModelId`, `default_style_profile_id -> styleProfileId`。

`chats`

- 对应前端 `Chat`。
- chat 可以属于 project，也可以独立存在。
- 生成时 chat 配置优先，其次 project 默认配置。

`messages`

- chat memory 的事实来源。
- 生成请求应先写 user message，再写 assistant message。

`chat_summaries`

- 长对话压缩记忆。
- 不一定直接返回前端，但 generation service 需要。

`outputs`

- 文档草稿。
- 前端当前 `POST /outputs { id }` 只有在 `/generate` 已经持久化 output 时才成立。
- 推荐 contract: `POST /generate` 创建 `outputs` 记录，`POST /outputs` 只把 `is_saved=true`。

### 3.4 Style / Training

`style_profiles`

- 对应前端 `StyleProfile`。
- `active_version_id` 表示当前用于生成的 version。
- `slug` 用于兼容当前 `/app` mock dropdown 的 `default/warm/direct`，backend 可把这些 keys 映射到用户自己的 profile UUID。
- 当前 `/app` mock dropdown 仍有 `default/warm/direct`。这些不应该作为全局 LoRA 共享给所有用户；backend 应在用户 onboarding 时为每个用户创建 default style rows，或让 frontend 改为读取 `/styles`。

`style_versions`

- 对应前端 `PromptLayerVersion`。
- 保存 `generated_version`, `short_description`, `status`, `constraints`, `remarks`, `adapter_id`。
- `adapter_id` 是 disposable runtime asset，不是 source of truth。

`source_files`

- 用户上传训练材料的文件记录。
- 保存 storage pointer、size、fingerprint、word/token count、processing status。
- 前端当前只发送 metadata，不足以训练；backend API 需要支持真实文件上传或 presigned upload。

`style_version_sources`

- version 和 source files 多对多。
- 一个 source file 可被多个 version 复用。

`training_jobs`

- 训练任务记录。
- 对应前端 `trainingJobId` 和 cancel action。
- 保存 GPU job id、状态、错误、metrics。
- 通过 `training_prompt_artifact_id` 关联 backend 上传给 GPU 的 prompt/package。

`training_prompt_artifacts`

- backend 渲染并上传给 GPU service 的训练 prompt/package 记录。
- 保存 `prompt_format`, `rendered_prompt`, `prompt_manifest`, `dataset_storage_uri`, `content_hash`, `gpu_upload_id`, `status`。
- 通过 composite FK 约束 `(style_version_id, base_model_id)` 必须匹配 `style_versions`。
- 这是“给 GPU 训练服务上传什么”的审计记录，不是 runtime generation prompt。

`paired_dataset_items`

- 产品最重要的 durable asset。
- 保存 `neutral_text -> target_text` 训练样本。
- base model 升级后，用这些 rows 重新训练新 LoRA，而不是重新向用户收集数据。

### 3.5 Chat Agent Runtime

`chat_agent_prompts`

- 每个 chat 挂载一条独特 agent prompt。
- 保存 `system_prompt`, `developer_prompt`, `prompt_variables`, `memory_policy`, `tool_policy`, `prompt_hash`。
- 通过 `chat_id` unique 保证当前 MVP 每个 chat 一个 active prompt；未来如果要 prompt history，可以拆 `revision`。
- 通过 composite FK 约束 `(style_version_id, base_model_id)`，保证 chat runtime base model 和 LoRA/style version 的训练 base model 一致。

## 4. Core Flow

### 4.1 Create Style

1. frontend 提交 style name、base model、constraints、remarks 和 source files。
2. backend 写 `style_profiles`。
3. backend 写 first `style_versions`，默认 `generated_version=V1`, `status=pending`。
4. backend 保存文件到 object storage，写 `source_files`。
5. backend 建立 `style_version_sources`。
6. offline pipeline 从 sources 生成 `paired_dataset_items`。
7. backend 根据 `base_model_id` 和 paired dataset 渲染训练 prompt/package。
8. backend 写 `training_prompt_artifacts` 并把 package 上传给 GPU service。
9. backend 创建 `training_jobs` 并通知 GPU service 使用该 artifact 开始训练。
10. job 成功后更新 `style_versions.status=ready` 和 `adapter_id`。

### 4.2 Generate

1. frontend 调 `POST /generate`，当前只传 `prompt/chatId`。
2. backend 读取 `chat_agent_prompts`，拿到该 chat 独有的 system/developer prompt、memory/tool policy。
3. backend 根据 chat/project 找到 `base_model_id`, `style_profile_id`, active `style_version_id`。
4. DB composite FK 保证 chat base model 和 style version training base model 一致。
5. backend 读取 `style_versions.adapter_id`。
6. backend 拼装 agent prompt + chat memory + user input，调用 vLLM multi-LoRA endpoint。
7. backend 写 `messages` 和 `outputs`。
8. 返回前端 `WorkspaceOutput`：`id`, `chatId`, `content`, `createdAt`。

### 4.3 Base Model Upgrade

1. 新增或启用 `base_models` row。
2. 找出需要迁移的 `style_profiles`。
3. 用 `paired_dataset_items` 为新 base model 渲染新的 `training_prompt_artifacts`。
4. 创建新 `style_versions` 和 `training_jobs`。
5. 训练成功后切换 `active_version_id`，并重建受影响 chat 的 `chat_agent_prompts`。
6. 旧 adapter 可删除；paired dataset 不能删。

## 5. API Contract 修订建议

前端当前可先兼容，但 backend v1 建议按以下方向收敛：

- Auth path 统一为 `/auth/login`, `/auth/register`, `/auth/logout`，或者明确改为 Supabase Auth 直连，backend 不做密码登录。
- `GET /base-models` 同时服务 `/app` 和 `/style`。当前 DB 临时兼容 `standard/creative/precise`，但长期应由 backend catalog 驱动 dropdown。
- `/app` 的 `default/warm/direct` style IDs 需要后端 onboarding 创建用户级 style profiles，并通过 `style_profiles.slug` 映射；长期更好是前端改成从 `/styles` 拉取真实用户 styles。
- `POST /generate` 入参保留 `prompt/chatId` 兼容前端，但 backend schema 应支持 `projectId/modelId/styleProfileId/styleVersionId`。
- `POST /generate` 不是裸 completion；必须走 chat agent orchestration：`chat_agent_prompts` + memory + matching LoRA adapter。
- `POST /outputs { id }` 只做 save/unsave 状态更新，不负责创建 output 正文。
- `/styles` 创建接口不能只接 `sourcesMetadata`；需要 multipart upload 或 `source_file_ids`。
- `/styles` 创建和 `/styles/{id}/versions` 创建都必须触发 training prompt artifact 生成和 GPU upload，不能只创建 metadata。
- style list API 建议只返回 sidebar summary；detail/versions 单独走 `/styles/{id}/versions`。

## 6. 设计边界

- live inference path 只能是 backend -> self-hosted vLLM + selected LoRA adapter。
- closed-source LLM 只能用于 offline data synthesis，不能进入 runtime generation。
- 不增加 post-processing style rewriter。
- LoRA adapter 是可丢弃 artifact；`paired_dataset_items` 是 source of truth。
