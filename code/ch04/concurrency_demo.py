"""第 4 章｜加餐实验：模型一次点两个工具，框架是并发跑还是排队跑？

正文里说"框架会把 is_concurrency_safe=True 的工具并发执行"。
光看时间线看不出来，因为 get_current_time / count_text 都太快了。
这里给两个工具各加 0.5 秒 sleep，跑两遍对比：

  第一遍：is_concurrency_safe 保持默认（True）
  第二遍：改成 False

看两条 TOOL_RESULT_END 的时间差：几乎同时 → 并发；差约 500ms → 排队。
"""

import asyncio
import os
import time

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionMode
from agentscope.tool import FunctionTool, Toolkit

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "")


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(api_key=API_KEY, base_url=BASE_URL or None),
        model=MODEL_NAME,
    )


async def slow_a(tag: str) -> str:
    """慢工具 A：等 0.5 秒后返回带标记的结果。

    Args:
        tag: 任意标记字符串。
    """
    await asyncio.sleep(0.5)
    return f"A 完成：{tag}"


async def slow_b(tag: str) -> str:
    """慢工具 B：等 0.5 秒后返回带标记的结果。

    Args:
        tag: 任意标记字符串。
    """
    await asyncio.sleep(0.5)
    return f"B 完成：{tag}"


async def run_once(label: str, safe: bool) -> None:
    toolkit = Toolkit(
        tools=[
            FunctionTool(slow_a, is_concurrency_safe=safe),
            FunctionTool(slow_b, is_concurrency_safe=safe),
        ],
    )
    agent = Agent(
        name="Buddy",
        system_prompt="必须调用工具，不要凭记忆回答。任务完成就简短回复。",
        model=build_model(),
        toolkit=toolkit,
    )
    agent.state.permission_context.mode = PermissionMode.BYPASS

    question = "请在这一轮里同时调用 slow_a 和 slow_b 两个工具，tag 都填 'demo'，把两个结果都告诉我。"
    print(f"=== {label}（is_concurrency_safe={safe}）===")
    print(f"[你] {question}")

    start = time.perf_counter()
    end_times: list[float] = []
    text_buf: list[str] = []

    async for event in agent.reply_stream(UserMsg(name="user", content=question)):
        kind = event.type.value
        if kind == "TEXT_BLOCK_DELTA":
            text_buf.append(event.delta)
        elif kind == "TOOL_CALL_START":
            ms = (time.perf_counter() - start) * 1000
            print(f"  {ms:7.0f}ms  TOOL_CALL_START  {event.tool_call_name}")
        elif kind == "TOOL_RESULT_END":
            ms = (time.perf_counter() - start) * 1000
            end_times.append(ms)
            print(f"  {ms:7.0f}ms  TOOL_RESULT_END  state={event.state}")
        elif kind == "REPLY_END":
            ms = (time.perf_counter() - start) * 1000
            print(f"  {ms:7.0f}ms  REPLY_END        {event.finished_reason}")

    if len(end_times) == 2:
        print(f"  → 两条结果相隔 {abs(end_times[1] - end_times[0]):.0f}ms")
    print(f"[Buddy] {''.join(text_buf)}")
    print()


async def main() -> None:
    await run_once("并发", safe=True)
    await run_once("串行", safe=False)


if __name__ == "__main__":
    asyncio.run(main())