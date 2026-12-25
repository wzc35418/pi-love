# AGENTS.md

本文件定义 AI 编码代理（Agent）在本仓库中的工作方式与项目约定。所有 Agent 在修改代码、提交变更或创建 PR 前必须先阅读本文件。

## 项目简介

- 项目名称：pi-love
- 一句话描述：（待补充）
- 当前状态：初始化阶段（仓库刚建立）

## 技术栈与目录

（待团队确定后补充：运行环境、依赖安装、启动方式、目录职责）

## 常用命令

```bash
# 安装依赖（待补充）
# 开发启动（待补充）
# 测试（待补充）
```

## Agent 协作规则

1. 先读后写：改动前先阅读相关目录、文档和本文件；不确定需求时先确认，不要臆测。
2. 小步提交：一次提交只做一件事，保持 diff 聚焦，不顺手改无关文件。
3. 拉取远端一律使用 `git pull --rebase`，保持线性历史。
4. 不提交敏感信息：密钥、token、密码、个人隐私数据一律不得入库；本地配置放 `.env` 等被忽略的文件。
5. 不擅自改历史：禁止 `git push --force`、重写已推送的历史，除非用户明确要求。
6. 完成后说明改了什么、为什么、如何验证。

## 提交规范（Conventional Commits）

提交信息格式：

```
<type>(<scope>): <description>

[optional body]

[optional footer]
```

常用 type：

| type | 用途 |
| --- | --- |
| feat | 新功能 |
| fix | 修复 bug |
| docs | 文档变更 |
| style | 格式调整，不影响逻辑 |
| refactor | 重构，不改变行为 |
| perf | 性能优化 |
| test | 测试相关 |
| chore | 构建、依赖、配置等杂项 |
| ci | CI 配置 |
| revert | 回滚 |

- description 用祈使句，简短明确，不以句号结尾。
- 破坏性变更在 footer 注明 `BREAKING CHANGE: ...`。
- 可附带 `Closes #123` 之类的 issue 关联。

示例：

```
docs: add empty README
feat(auth): support phone login
fix(api): handle empty response body
```

## 分支与 PR 流程

- 主分支：`master`（如需改为 `main` 请团队统一）
- 功能分支：`feat/<short-name>`、`fix/<short-name>`
- 合并前至少自测通过；PR 描述说明动机、改动点、验证方式。

## 代码风格

- （待补充：语言、格式化工具、lint 规则）
- 小函数、清晰命名、必要注释；不引入未讨论的新依赖。

## 安全与隐私

- 不在代码、日志、提交信息中暴露密钥或用户数据。
- 涉及鉴权、支付等敏感逻辑的改动，需要在 PR 中明确说明影响。
