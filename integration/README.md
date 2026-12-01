# 游戏 UI 拆分接入包 · V1.0.0

本服务接受游戏 UI 截图，产出唯一资产 PNG、包含图层位置与层级的 Manifest、重组预览和可选 Unity ZIP。API 和 Worker 负责执行，接入方使用自己的前端和 Agent。

## 快速验收

从 ZIP 根目录复制 `integration/config.example.env` 为 `integration.env`。填写独立测试数据库密码和至少 32 字符的临时服务令牌。可用 `python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成令牌。演示使用隔离数据库 schema 和离线测试素材。

在 PowerShell 启动演示服务。Windows 路径通过挂载传入。

```powershell
$demo = (Resolve-Path integration/demo.py).Path
docker compose --env-file integration.env -f integration/compose.yaml build api
docker compose --env-file integration.env -f integration/compose.yaml run --rm --service-ports --volume "${demo}:/studio/demo.py:ro" api python /studio/demo.py
```

在另一个终端给 `GAMEUI_INTEGRATION_TOKEN` 设置相同的测试令牌，安装 `httpx`，然后执行：

```powershell
python -m pip install httpx
python integration/examples/split.py skills/game-ui-to-ugui/assets/example-backpack/preview.png --key offline-demo --approve --output demo-unity.zip
```

预期状态为 `awaiting_confirmation` → `producing` 或直接 `completed`。离线样例包含 1 项透明 PNG 和 1 条图层，查询响应标记 `fixture: true`。再次用同一键提交会返回同一任务；演示包名包含 `test-fixture`。

## 自部署

设置 `integration.env` 中的模型密钥、模型名和三项调用预留上限。金额使用整数分。直连 Ark 可保留兼容地址为空；兼容网关填写 HTTPS 地址和相应的 `edits` 或 `seedream` 接口。如果网关需要流式视觉响应，将 `GAMEUI_STREAMING_GATEWAY_URL` 设为与兼容地址相同的 URL。仅在所选视觉模型输出归一化坐标时填写 `GAMEUI_NORMALIZED_GROUNDING_MODEL`。用以下命令建立独立服务账号和项目，`--quota-fen` 需要换成实际授权的账号额度。

```powershell
docker compose --env-file integration.env -f integration/compose.yaml build api
docker compose --env-file integration.env -f integration/compose.yaml run --rm api python -m backend.integration_setup --email partner@example.invalid --quota-fen 10000
```

把返回的项目 ID 填到 `GAMEUI_INTEGRATION_PROJECT`，设置服务令牌，启动 API 与 Worker。

```powershell
docker compose --env-file integration.env -f integration/compose.yaml up -d api worker
```

服务默认监听本机 8011。外部合作方可通过其服务端和部署方的 HTTPS 入口访问，令牌存放于服务端。账号、任务队列和交付材料使用部署方自己的数据库和卷。

后续可用相同邮箱和项目名重新运行配置命令。省略 `--quota-fen` 会保留现有额度，显式传入额度会更新账号上限并写入变更记录。

## 接入流程

所有业务请求使用 `Authorization: Bearer <服务令牌>`。ZIP 内的 `contracts/openapi.json` 可直接用于生成客户端。运行中的服务在 `/integration/v1/openapi.json` 提供相同定义。

| 操作 | 接口与约定 |
| --- | --- |
| 提交分析 | `POST /integration/v1/runs`，multipart 字段 `image`、`name`、可选 `notes`，加 `Idempotency-Key`。返回 HTTP 202 与 `runId` |
| 查询任务 | `GET /integration/v1/runs/{run}`。轮询 `status`、`progress`、`lastEvent`、`assets` 和 `warnings`。已发布素材的 `downloadUrl` 使用同一个令牌 |
| 确认生产 | `POST /integration/v1/runs/{run}/approve`，提交 `planVersion`、可选 `excluded` 和 `excludedLayers`。对等的重复确认复用回执 |
| 下载交付 | `GET /integration/v1/runs/{run}/delivery?revision=1&format=unity`。格式支持 `png`、`manifest`、`preview`、`standard` 和 `unity`。响应头记录版本及整屏复核状态 |
| 整屏复核 | 用户确认交付预览后，`POST /integration/v1/runs/{run}/review` 提交当前 `revision` |

同一幂等键更换图片、名称或补充要求会得到 HTTP 409。任务查询结果为 `uncertain` 时保留 `unknownCalls`，由接入方展示待核实记录。真实分析和生产按部署额度预留，`reservedFen` 与 `productionEstimateFen` 用于展示预留及生产估计。状态为 `partial` 时，已发布版本可以按草稿下载，缺件在 `failures` 和包内报告中可见。

项目的拆分与生图 Skill 在任务创建时取快照。Unity 打包沿用部署中当前有效的 UGUI 结构和导出配置。 [对接方调用 Skill](skills/game-ui-split-agent/SKILL.md) · [拆分与交付规则](../skills/game-ui-to-ugui/SKILL.md)
