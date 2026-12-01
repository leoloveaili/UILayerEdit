# UILayerEdit-Game UI Studio

把高保真游戏 UI 截图拆成透明 PNG、可复用美术资产和可编辑的 Unity UGUI 工程素材。网站提供拆分工作台、任务记录、资产库和运营后台。外部 Agent 也可以通过 HTTP API 接入同一生产流程。

## 工作流程

1. 上传截图，查看识别出的唯一资产、图层位置和拆分提示。
2. 确认生产范围，跟踪逐件交付。可以重做或替换素材。
3. 核对重组预览，按版本下载透明 PNG、Manifest 或 Unity ZIP。
4. 在 Unity 中使用随包导入器生成可编辑的 UGUI Prefab。
   <img width="2093" height="1327" alt="image" src="https://github.com/user-attachments/assets/bbdc40d2-116b-4ba6-ba7d-11d910a252cf" />


![背包布局演示](frontend/src/assets/case-backpack.webp)

<img width="2390" height="1175" alt="image" src="https://github.com/user-attachments/assets/506294f3-87be-4f7f-9e1d-e6e9d0cdb1c5" />
<img width="2328" height="1277" alt="image" src="https://github.com/user-attachments/assets/21a3dd12-5e9a-4621-b04b-b2247df1fc5e" />
<img width="2361" height="1326" alt="image" src="https://github.com/user-attachments/assets/331bbf39-e8b5-444b-ac64-078af87da28f" />
<img width="2533" height="1294" alt="image" src="https://github.com/user-attachments/assets/9225df7e-5a8d-47eb-8273-8e2077fe7222" />
<img width="2509" height="1249" alt="image" src="https://github.com/user-attachments/assets/82468f90-7f61-447c-bbdf-3d38018d005c" />
<img width="2496" height="1464" alt="image" src="https://github.com/user-attachments/assets/978b9156-6bdf-4753-860d-5dea617d757a" />




## 启动完整 SaaS

需要 Docker Compose、Node.js 和 pnpm。以下命令适用于 PowerShell。运行前，在 `.env.m2.local` 中填写随机数据库密码与首次管理员密码。管理员密码长度为 12 至 256 字符。

```powershell
Copy-Item .env.example .env.m2.local
pnpm -C frontend install --frozen-lockfile
pnpm -C frontend run build
docker compose --env-file .env.m2.local --profile production up -d --build
```

- 工作台默认监听 `http://127.0.0.1:8002`。首页上传图片后，注册或登录即可继续任务。
- 管理后台位于 `/admin`。首次启动使用用户名 `admin` 和 `GAMEUI_ADMIN_BOOTSTRAP_PASSWORD` 中设置的密码。数据库只保存密码哈希。修改管理员密码后，旧密码失效。
- 要在后台保存模型密钥，先运行 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/admin-access.ps1` 初始化本地加密主密钥，再重启 API 和 Worker。
- 使用真实模型时，配置视觉模型、参考图生图模型及三项调用额度，然后在运营后台为测试账号分配额度。模型支持火山方舟和兼容网关，类型由部署配置决定。
- 默认使用 PostgreSQL 和共享制品卷。需要私有 S3 时，按 `.env.example` 和 `compose.s3.yaml` 配置。保留数据库、制品卷和同一把加密主密钥用于恢复。默认部署面向本机访问。

## 作为其他 Agent 的工具

接入方可以独立部署轻量版本，先用隔离离线样例验收。离线素材标记为 `fixture`。输入真实截图需要配置自己的模型凭据和调用额度。

- [接入部署与 API 操作](integration/README.md) · [OpenAPI](contracts/openapi.json)
- [Python 调用示例](integration/examples/split.py) · [Agent 调用 Skill](integration/skills/game-ui-split-agent/SKILL.md)
- [拆分与 UGUI Skill](skills/game-ui-to-ugui/SKILL.md) · [Unity 导入说明](skills/game-ui-to-ugui/references/unity.md)

## 开发与校验

```bash
python -m venv .venv
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q backend/tests
python -m unittest discover -s skills/game-ui-to-ugui/scripts/tests
```

安装依赖前激活虚拟环境。PostgreSQL 测试需要 `GAMEUI_TEST_PG_DSN`，对象存储测试需要独立测试桶和 `GAMEUI_TEST_S3_*` 参数。模型测试使用测试替身。前端示例与回归截图由 `python scripts/generate_demo_assets.py` 生成。

## 许可证

项目源码以 Apache License 2.0 发布。随附字体遵循其自身许可。[Apache 2.0](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
