# hello-workbuddy

跟着 [mini-workbuddy](https://github.com/datawhalechina/mini-workbuddy) 教程，从零手写一个命令行 AI 工作助手。

## 环境

依赖用 [uv](https://docs.astral.sh/uv/) 管理，Python 3.12。

```bash
uv sync                 # 按 uv.lock 还原环境
cp .env.example .env    # 填 API Key / BASE_URL / MODEL
```

`.env` 里 `OPENAI_BASE_URL` 必须带 `/v1`，否则请求会打到网页而非 API。

## 运行

```bash
uv run python code/ch01/main.py
```

## 目录

| 路径 | 内容 |
| --- | --- |
| `code/ch01/` | 第 1 章：创建 Agent，和它聊第一句 |
| `code/ch02/` | 第 2 章：Msg 结构、role 约束、Event 事件流 |
| `code/ch03/` | 第 3 章：FunctionTool 与 Toolkit，给 Agent 装上工具 |
| `code/ch04/` | 第 4 章：手写 ReAct 循环，再用事件时间线看框架版 |
| `code/ch05/` | 第 5 章：LocalWorkspace 工作区、路径锚点与 offloader |
| `code/ch06/` | 第 6 章：FunctionTool / ToolBase 自定义工具与 Pydantic 参数 |
| `code/ch07/` | 第 7 章：权限模式、规则与人在环确认 |
| `code/ch08/` | 第 8 章：结构化输出拿方案、选方案与批准执行两道关 |
| `docs/` | 章节正文 |

## 进度

- [x] 第 1 章　我们究竟要造什么
- [x] 第 2 章　读懂一次对话
- [x] 第 3 章　给它一双手
- [x] 第 4 章　解剖 ReAct 循环
- [x] 第 5 章　装进一个工作区
- [x] 第 6 章　工具不够用就自己造
- [x] 第 7 章　别让它乱删东西
- [x] 第 8 章　别乱猜，先问一句