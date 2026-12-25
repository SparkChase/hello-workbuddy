"""第 7 章（下）｜别让它乱删东西：权限模式 + 人在环确认。

    uv run python code/ch07/main.py

比第 6 章多了什么：
  1. 去掉第 5 章那句 `PermissionMode.BYPASS`，换成 DEFAULT
  2. 人在环：模型申请调用工具时，框架先抛 REQUIRE_USER_CONFIRM，整轮暂停
  3. 一个手写的确认循环：允许 / 拒绝 / 始终允许，再用 reply_id 从断点续跑

注意：第 5 章的 LocalWorkspace 只是锚点，不是笼子；这一章的权限判定才是那道闸机。
"""

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Windows 终端默认不是 UTF-8，中文会乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.event import (
    ConfirmResult,
    EventType,
    UserConfirmResultEvent,
)
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import (
    PermissionBehavior,
    PermissionEngine,
    PermissionMode,
    PermissionRule,
)
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "")

# 工作区目录用相对路径，落在本脚本旁边；下面先 chdir 到脚本目录
WORKDIR = "./sandbox"
BASE_DIR = Path(__file__).resolve().parent


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(api_key=API_KEY, base_url=BASE_URL or None),
        model=MODEL_NAME,
    )


def render(event) -> None:
    """把事件渲染成终端输出（只挑三类关键事件）。"""
    if event.type == EventType.TEXT_BLOCK_DELTA:
        print(getattr(event, "delta", ""), end="", flush=True)
    elif event.type == EventType.TOOL_CALL_START:
        print(f"\n  → 调用 {getattr(event, 'tool_call_name', '')}", flush=True)
    elif event.type == EventType.TOOL_RESULT_END:
        print(f"    完成（{getattr(event, 'state', '')}）", flush=True)


async def run_with_confirmation(agent: Agent, question: str) -> None:
    """跑一轮回复；遇到需要确认的工具调用，就地问用户。"""
    inputs = UserMsg(name="user", content=question)
    print(f">>> 你：{question}")

    # 外层 while True 管「暂停 → 问问用户 → 续跑」；正常情况下一次就 return
    while True:
        pending = None

        async for event in agent.reply_stream(inputs):
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break                    # 停在这里，不是结束这一轮
            render(event)

        # 没有待确认项，说明这一轮真结束了
        if pending is None:
            print("\n")
            return

        # 有待确认项：逐个问用户
        # 模型可能并行发起多个工具调用，所以 confirm_results 是列表，逐条对应
        results = []
        for tool_call in pending.tool_calls:
            print(f"\n  ⚠ 需要确认：{tool_call.name}")
            print(f"    参数：{tool_call.input}")
            answer = input("    允许执行？[y] 允许 / [n] 拒绝 / [a] 始终允许 > ")
            answer = answer.strip().lower()

            # 选 a：把这一次的批准固化成一条 allow 规则，下次不再问
            rules = []
            if answer == "a":
                rule = PermissionRule(
                    tool_name=tool_call.name,
                    rule_content="",      # 留空 = 匹配这个工具的一切调用
                    behavior=PermissionBehavior.ALLOW,
                    source="user",
                )
                # 规则要通过引擎写进去，不能自己往容器里 append（那是 dict）
                PermissionEngine(agent.state.permission_context).add_rule(rule)
                rules.append(rule)
                print(f"    已记住：今后 {tool_call.name} 直接放行")

            results.append(
                ConfirmResult(
                    confirmed=answer in ("y", "a"),   # 拒绝和允许只差这一个布尔
                    tool_call=tool_call,              # 必填，框架靠它的 id 对齐调用
                    rules=rules,
                ),
            )

        # 把确认结果交回去，Agent 从暂停处继续。
        # reply_id 必须来自刚才让你 break 的那个事件，不能自己造。
        inputs = UserConfirmResultEvent(
            reply_id=pending.reply_id,
            confirm_results=results,
        )


async def main() -> None:
    # chdir 到脚本目录：从仓库根运行也能把工作区固定落在 code/ch07/sandbox
    os.chdir(BASE_DIR)
    os.makedirs(WORKDIR, exist_ok=True)
    # 放一份已存在的 notes.md：Write 的「先读后写」会先让模型 Read 一遍
    notes = os.path.join(WORKDIR, "notes.md")
    if not os.path.exists(notes):
        with open(notes, "w", encoding="utf-8") as f:
            f.write("- 昨天：搭好了工作区的骨架。\n")

    async with LocalWorkspace(workdir=WORKDIR) as workspace:
        tools = await workspace.list_tools()
        instructions = await workspace.get_instructions()

        agent = Agent(
            name="Buddy",
            system_prompt=(
                "你叫 Buddy，是一个文件管理助手。所有文件操作都在当前工作区内完成。"
                "\n\n" + instructions
            ),
            model=build_model(),
            toolkit=Toolkit(tools=tools),
            offloader=workspace,
        )

        # 第 5 章这里是 BYPASS（把闸机焊死），这一章收回 DEFAULT：
        # 会写文件的工具在执行前一律停下来问用户
        agent.state.permission_context.mode = PermissionMode.DEFAULT
        print("=" * 70)
        print(f"当前权限模式：{agent.state.permission_context.mode.value}")
        print("说明：DEFAULT 模式下，会写文件的操作需要你确认。")
        print("=" * 70)
        print()

        await run_with_confirmation(
            agent,
            "把工作区里 notes.md 的内容改成三行：今天做了什么、遇到什么问题、明天计划。",
        )


if __name__ == "__main__":
    asyncio.run(main())