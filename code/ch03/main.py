"""第 3 章｜给它一双手：把工具装进 Agent，让它真能查时间、数数、写代码。

和第 2 章比只多了一层东西：
  1. Toolkit —— 工具注册表
  2. 两个自定义工具（get_current_time / count_text）
  3. 三个内置工具（Read / Write / Bash）

三个问题依次跑完，最后再跑一遍"事件视角"，看看工具调用是怎么发生的。
"""

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from tools import build_toolkit

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionMode

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "")


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(api_key=API_KEY, base_url=BASE_URL or None),
        model=MODEL_NAME,
    )


async def main() -> None:
    # 切到脚本所在目录：让模型写出的 fizz.py 落在 code/ch03/，
    # 后面 `python fizz.py` 也能就近找到它。
    os.chdir(Path(__file__).resolve().parent)

    toolkit = build_toolkit()

    # 打印模型看到的工具清单
    print("=" * 66)
    print("模型能看到的工具清单")
    print("=" * 66)
    for schema in await toolkit.get_tool_schemas():
        fn = schema.get("function", schema)
        params = fn.get("parameters", {}).get("properties", {})
        first_line = (fn.get("description") or "").splitlines()[0]
        print(f"· {fn.get('name'):<18} 参数：{list(params.keys()) or '无'}")
        print(f"  {first_line}")
    print()

    agent = Agent(
        name="Buddy",
        system_prompt=(
            "你叫 Buddy，是一个住在命令行里的工作助手。"
            "需要用工具获取信息时必须调用工具，不要凭记忆猜测。短答即可。"
        ),
        model=build_model(),
        toolkit=toolkit,
    )

    # 命令行脚本没有确认界面。Bash 这类工具默认会"停下来等人点头"，
    # 没有界面就会卡住。先整体放行，第 7 章再换真正的审批流程。
    agent.state.permission_context.mode = PermissionMode.BYPASS

    # 把当前解释器所在的目录插到 PATH 最前面，
    # 这样模型在命令里写 `python xxx.py` 时，shell 找到的就是跑 main.py 的这个 python。
    os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")

    questions = [
        "现在几点？今天星期几？",
        "帮我数一下这句话有多少字：今天天气不错，适合写代码。",
        # 第三问故意"写 + 跑"，一次触发 Write 和 Bash 两个工具
        "把 1 到 20 的 FizzBuzz 写成 fizz.py，然后用 python fizz.py 跑一遍，把标准输出原样贴给我。",
    ]

    for question in questions:
        print(f"[你] {question}")
        reply = await agent.reply(UserMsg(name="user", content=question))
        print(f"[Buddy] {reply.get_text_content()}")
        print()

    # ------------------------------------------------------------------
    # 换一个视角看工具调用：这次不只看结果，而是看事件
    # ------------------------------------------------------------------
    print("=" * 66)
    print("事件视角：一次工具调用在事件流里长什么样")
    print("=" * 66)
    question = "现在几点？"
    print(f"[你] {question}")
    texts = []
    async for event in agent.reply_stream(UserMsg(name="user", content=question)):
        kind = event.type.value
        if kind == "TEXT_BLOCK_DELTA":
            texts.append(event.delta)
            continue
        if kind.endswith("_DELTA"):
            continue
        if kind == "TOOL_CALL_START":
            print(f"  [模型发起] TOOL_CALL_START      name={event.tool_call_name!r}")
        elif kind == "TOOL_RESULT_END":
            print(f"  [框架执行完] TOOL_RESULT_END      state={event.state!r}")
        elif kind == "MODEL_CALL_START":
            print("  [再问模型] MODEL_CALL_START")
        elif kind == "REPLY_END":
            print(f"  [收工] REPLY_END              finished_reason={event.finished_reason!r}")
    print(f"[Buddy] {''.join(texts)}")


if __name__ == "__main__":
    asyncio.run(main())