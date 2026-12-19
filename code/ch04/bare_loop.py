"""第 4 章（上）｜不用框架，手写一遍 ReAct 循环。

这个文件不 import agentscope，直接调 OpenAI SDK。
目的只有一个：看清循环的本质——

    问模型 → 它要工具 → 我替它执行 → 结果回填 → 再问一遍

直到它不再要工具为止。写完之后再看 main.py，就知道框架替你做了什么。
"""

import asyncio
import json
import os
from datetime import datetime

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

client = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL or None)


# ---------------------------------------------------------------------------
# 一、工具的真实实现（和第 3 章一模一样，只是这里不经过 FunctionTool）
# ---------------------------------------------------------------------------
def get_current_time() -> str:
    """获取当前的日期和时间。"""
    now = datetime.now()
    week = "一二三四五六日"[now.weekday()]
    return now.strftime("%Y-%m-%d %H:%M:%S") + f"，星期{week}"


def count_text(text: str) -> str:
    """统计一段文本的字符数与中文字数。"""
    chinese = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return f"总字符数 {len(text)}，其中中文 {chinese} 个字。"


# 名字 → 函数：模型给名字，我们按名字查表
REGISTRY = {"get_current_time": get_current_time, "count_text": count_text}

# 最近一次循环留下的历史，主程序用它演示"结果怎么和调用配对"
LAST_MESSAGES: list[dict] = []


# ---------------------------------------------------------------------------
# 二、手写的工具说明书（框架会自动生成，这里只能自己写）
# ---------------------------------------------------------------------------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "获取当前的日期和时间。用户问时间、日期、星期时必须调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "count_text",
            "description": "统计一段文本的字符数与中文字数。",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "需要统计的文本"},
                },
                "required": ["text"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# 三、循环本体
# ---------------------------------------------------------------------------
async def bare_loop(question: str, max_iters: int = 5) -> str:
    """最朴素的 ReAct 循环。整个函数就是一台机芯。"""
    global LAST_MESSAGES
    messages = [
        {"role": "system", "content": "你叫 Buddy，需要用工具获取信息时必须调用工具。"},
        {"role": "user", "content": question},
    ]
    LAST_MESSAGES = messages

    for i in range(1, max_iters + 1):
        # 1. 把整份历史 + 工具清单发给模型
        resp = await client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
        )
        choice = resp.choices[0].message
        finish = resp.choices[0].finish_reason
        print(f"  [第 {i} 轮] tool_calls={len(choice.tool_calls or [])} finish_reason={finish}")

        # 2. 没要工具，说明它准备直接回答了 —— 循环在这里停
        if not choice.tool_calls:
            return choice.content or ""

        # 3. 要了工具：把这次 assistant 消息原样存回历史
        #    注意 tool_calls 必须留着，它是下面 tool 消息的"出身证明"
        messages.append(
            {
                "role": "assistant",
                "content": choice.content,
                "tool_calls": [tc.model_dump() for tc in choice.tool_calls],
            },
        )

        # 4. 逐个执行，结果作为 tool 消息追加，编号用 tc.id 配对
        for tc in choice.tool_calls:
            name = tc.function.name
            try:
                # 模型偶尔会编出不存在的工具名，先查表
                if name not in REGISTRY:
                    raise LookupError(f"没有名为 {name} 的工具。可用工具：{', '.join(REGISTRY)}")
                # 参数解析也放在 try 里：它可能吐出半截 JSON
                args = json.loads(tc.function.arguments or "{}")
                print(f"           → 调用 {name}({args})")
                result = REGISTRY[name](**args)
            except Exception as exc:
                # 失败也是一种结果，回填给模型让它自己想办法
                result = f"工具执行失败：{exc}"
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": str(result),
                },
            )
        # 5. 回到循环开头，带着新上下文再问一次模型

    return (
        f"（循环转满 {max_iters} 轮仍未收敛，任务没有完成。"
        f"可以把 max_iters 调大后重试）"
    )


def dump_history(messages: list[dict]) -> None:
    """把最终的历史摊开：谁说了什么、哪条结果配哪次调用。"""
    print("\n--- 循环留下的历史（节选骨架）---")
    for m in messages:
        if m["role"] == "tool":
            print(f"  role=tool    tool_call_id={m['tool_call_id']}  content={m['content'][:40]!r}")
        elif m["role"] == "assistant":
            ids = [tc["id"] for tc in m.get("tool_calls", [])]
            print(f"  role=assistant  content={m['content']!r}  tool_calls_ids={ids}")
        else:
            print(f"  role={m['role']:<8} content={m['content'][:40]!r}")


async def main() -> None:
    question = "现在几点？顺便数一下这句话有多少字：手写循环其实不复杂。"
    print(f"[你] {question}")
    answer = await bare_loop(question)
    print(f"[Buddy] {answer}")
    dump_history(LAST_MESSAGES)


if __name__ == "__main__":
    asyncio.run(main())