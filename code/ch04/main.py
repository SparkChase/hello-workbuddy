"""第 4 章（下）｜换成 Agent，用事件流把 ReAct 循环的每一拍摊开。

同样的任务、同样的工具，这次交给 AgentScope 的 Agent 跑。
手写版里那个 `for i in range(...)` 不见了，但它没消失——
它变成了你面前这行 `async for event in agent.reply_stream(...)`。
"""

import asyncio
import os
import sys
import time

from bare_loop import count_text, get_current_time

from dotenv import load_dotenv

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionMode
from agentscope.tool import Bash, FunctionTool, Read, Toolkit, Write

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "")


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(api_key=API_KEY, base_url=BASE_URL or None),
        model=MODEL_NAME,
    )


def build_toolkit() -> Toolkit:
    # 工具的实现直接来自 bare_loop.py，两边跑的是同一份代码
    return Toolkit(
        tools=[
            FunctionTool(get_current_time),
            FunctionTool(count_text),
            Read(),
            Write(),
            Bash(),
        ],
    )


# ---------------------------------------------------------------------------
# 事件时间线：哪些事件上屏、缩进几层、每行挑哪个字段
# ---------------------------------------------------------------------------

# 事件名 → 缩进层级。记的是"这条事件属于哪一层决策"，不是时间上嵌在谁里面。
DEPTH = {
    "REPLY_START": 0,
    "REPLY_END": 0,
    "MODEL_CALL_START": 1,
    "MODEL_CALL_END": 1,
    "REQUIRE_USER_CONFIRM": 1,  # 第 7 章才有确认环节，本章走 BYPASS 不会触发
    "TOOL_CALL_START": 2,
    "TOOL_RESULT_END": 2,
}

# 不展示的事件：没有载荷的过渡事件，以及框架注入的提示
IGNORE_EVENTS = {
    "TOOL_CALL_END",
    "TOOL_RESULT_START",
    "TEXT_BLOCK_START",
    "TEXT_BLOCK_END",
    "THINKING_BLOCK_START",
    "THINKING_BLOCK_END",
    "HINT_BLOCK",
}


def payload(event) -> str:
    """一个事件带着一堆字段，屏幕上只放最该看的那个。"""
    kind = event.type.value
    if kind == "MODEL_CALL_END":
        return f"in={event.input_tokens} out={event.output_tokens}"
    if kind == "TOOL_CALL_START":
        return event.tool_call_name
    if kind == "TOOL_RESULT_END":
        return event.state
    if kind == "REPLY_END":
        return event.finished_reason
    return ""


async def run_with_trace(agent: Agent, question: str) -> None:
    """把一次 reply_stream 摊成"层级 + 耗时"的时间线。"""
    start = time.perf_counter()
    text_buf: list[str] = []
    think_buf: list[str] = []
    stats = {"model_calls": 0, "tool_calls": 0, "in": 0, "out": 0}

    print(f"[你] {question}")
    print("-" * 70)

    async for event in agent.reply_stream(UserMsg(name="user", content=question)):
        kind = event.type.value

        # 逐字增量不属于时间线，但我们把它攒起来，等这一轮模型说完整段印出
        if kind == "TEXT_BLOCK_DELTA":
            text_buf.append(event.delta)
            continue
        if kind == "THINKING_BLOCK_DELTA":
            think_buf.append(event.delta)
            continue
        if kind.endswith("_DELTA") or kind in IGNORE_EVENTS:
            continue

        elapsed = (time.perf_counter() - start) * 1000
        indent = "  " * DEPTH.get(kind, 1)

        # 模型这一轮说的正文，放在 MODEL_CALL_END 时整段印出
        # （思考增量不展开，否则满屏都是模型的内心独白）
        if kind == "MODEL_CALL_END":
            if think_buf:
                print(f"            \uff08思考 {len(''.join(think_buf))} \u5b57\uff0c\u4e0d\u5c55\u5f00\uff09")
                think_buf.clear()
            if text_buf:
                print(f"            （正文）{''.join(text_buf)}")
                text_buf.clear()

        print(f"{elapsed:8.0f}ms  {indent}{kind:<22} {payload(event)}")

        # 顺手统计最后那行汇总
        if kind == "MODEL_CALL_START":
            stats["model_calls"] += 1
        elif kind == "MODEL_CALL_END":
            stats["in"] += event.input_tokens
            stats["out"] += event.output_tokens
        elif kind == "TOOL_CALL_START":
            stats["tool_calls"] += 1
        elif kind == "REPLY_END":
            total = (time.perf_counter() - start) * 1000
            print("-" * 70)
            print(
                f"模型调用 {stats['model_calls']} 次｜工具调用 {stats['tool_calls']} 次"
                f"｜token in={stats['in']} out={stats['out']}｜总耗时 {total:.0f}ms"
            )


async def main() -> None:
    agent = Agent(
        name="Buddy",
        system_prompt=(
            "你叫 Buddy，是一个住在命令行里的工作助手。"
            "需要用工具获取信息时必须调用工具。回答简短。"
        ),
        model=build_model(),
        toolkit=build_toolkit(),
        react_config=ReActConfig(max_iters=10),
    )

    # 命令行脚本没有确认界面，Bash 这类工具默认会停下来等人点头，先整体放行
    agent.state.permission_context.mode = PermissionMode.BYPASS

    os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")

    await run_with_trace(agent, "现在几点？顺便数一下这句话有多少字：手写循环其实不复杂。")


if __name__ == "__main__":
    asyncio.run(main())