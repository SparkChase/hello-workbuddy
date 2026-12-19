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
| `docs/` | 章节正文 |

## 进度

- [x] 第 1 章　我们究竟要造什么
- [x] 第 2 章　读懂一次对话
- [x] 第 3 章　给它一双手
- [x] 第 4 章　解剖 ReAct 循环