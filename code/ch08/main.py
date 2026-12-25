"""第 8 章（下）｜别乱猜，先问一句：模型给方案，用户来拍板。

    uv run python code/ch08/main.py

模型拿不准的时候不要自己拍板。它给出几个方案，用户挑一个、再确认一次，
代码才动手。拒绝就一步不走，把结果交回模型，对话继续。

两道关：
  choose_option    回答「做哪个」——把方案摆成菜单，含 [0] 都不做
  confirm_execution 回答「现在做不做」——选方案不等于批准执行

注意：这里把权限模式设成 BYPASS，是因为业务上的拍板已经在菜单这一步做完，
第 7 章那层安全确认在这个一口气跑完的 demo 里跳过。换成真实目录必须撤掉。
"""

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.event import EventType
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionMode
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "")

WORKDIR = "./sandbox"
BASE_DIR = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# 一、要模型交出来的结构：一个问题 + 几个方案 + 一句理由
#    字段的 description 就是写给模型看的「填写说明」，边界要写清楚
# ---------------------------------------------------------------------------
class ActionOption(BaseModel):
    """一个候选方案。"""

    label: str = Field(description="方案的短名，一句话以内")
    detail: str = Field(description="这个方案具体做什么，让用户看得懂后果")
    risk: str = Field(description="风险等级，涉及删除或外发时为高")


class ActionPlan(BaseModel):
    """模型给出的待拍板方案。"""

    question: str = Field(description="需要用户回答的问题")
    options: list[ActionOption] = Field(description="两到四个候选方案，按推荐程度排序")
    reason: str = Field(description="为什么这件事要交给用户决定，而不是模型自己定")


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(api_key=API_KEY, base_url=BASE_URL or None),
        model=MODEL_NAME,
        context_size=32_768,
    )


def render(event) -> None:
    if event.type == EventType.TEXT_BLOCK_DELTA:
        print(getattr(event, "delta", ""), end="", flush=True)
    elif event.type == EventType.TOOL_CALL_START:
        print(f"\n  → {getattr(event, 'tool_call_name', '')}", flush=True)


async def build_agent(workspace: LocalWorkspace) -> Agent:
    tools = await workspace.list_tools()
    instructions = await workspace.get_instructions()

    agent = Agent(
        name="Buddy",
        system_prompt=(
            "你叫 Buddy，一个文件助手。拿不准的时候先给方案让用户选，不要自己定。\n\n"
            + instructions
        ),
        model=build_model(),
        toolkit=Toolkit(tools=tools),
        offloader=workspace,
    )
    # 业务上的拍板由下面的菜单做，第 7 章那层安全确认在这个 demo 里跳过。
    # 敢这么写是因为工作目录是 ./sandbox，跑坏了删掉重来就行；换成真实目录必须撤掉。
    agent.state.permission_context.mode = PermissionMode.BYPASS
    return agent


def choose_option(plan: ActionPlan) -> ActionOption | None:
    """第一道关：把模型给的选项摆出来，让用户挑一个。"""
    print(f"\n{plan.question}")
    print(f"模型的理由：{plan.reason}")
    for i, opt in enumerate(plan.options, 1):
        print(f"  [{i}] {opt.label}（风险 {opt.risk}）{opt.detail}")
    print("  [0] 都不做")                    # 这一项别省：不然只能在几个都不想选的里挑一个

    # 教程原版这里没做输入校验，输 abc 或越界编号会直接抛异常；
    # 真做界面时这是第一件要补的事，这里补上重试
    while True:
        raw = input("选一个编号 > ").strip()
        if raw == "0":
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(plan.options):
            return plan.options[int(raw) - 1]
        print(f"  请输入 0 到 {len(plan.options)} 之间的编号。")


def confirm_execution(option: ActionOption) -> bool:
    """第二道关：再问一次，同意才往下走。选方案 ≠ 同意现在执行。"""
    answer = input(f"确认执行「{option.label}」？[y/N] ").strip().lower()
    return answer == "y"


def prepare_files() -> None:
    """在工作区里放几份材料，让「清一清」这句话有东西可清。"""
    os.makedirs(WORKDIR, exist_ok=True)
    samples = {
        "README.md": "# 项目说明\n\n示例项目，用于演示第 8 章的方案选择。\n",
        "notes.md": "- 昨天的记录\n",
        "draft.md": "# 草稿\n\n待整理。\n",
        "tmp_1.tmp": "临时文件 1\n",
        "tmp_2.tmp": "临时文件 2\n",
    }
    for name, content in samples.items():
        path = os.path.join(WORKDIR, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)


async def main() -> None:
    os.chdir(BASE_DIR)
    prepare_files()

    async with LocalWorkspace(workdir=WORKDIR) as workspace:
        agent = await build_agent(workspace)

        # 一句含糊、又带点风险的请求：模型不知道你要哪个，该问而不是猜
        risky = "工作区里文件有点乱，帮我清一清，顺便把摘要发到 13900001111。"
        print(f">>> 你：{risky}\n")

        # structured_schema 会被框架包装成一个只在这次回复里存在的工具
        # GenerateStructuredOutput，模型调用它，参数按 schema 校验
        plan_msg = await agent.reply(
            UserMsg(name="user", content=risky),
            structured_schema=ActionPlan,
        )
        # 坑：这一轮 get_text_content() 拿到的是框架写死的占位英文
        # "The required structured output is generated."，不是模型说的话。
        # 方案在 structured_output（dict）里。
        plan = ActionPlan(**plan_msg.structured_output)

        option = choose_option(plan)

        if option is None:
            # 选 [0]：什么都不做，一般不回话
            print("\n[停止] 你选了都不做，代码一步没动。")
        elif not confirm_execution(option):
            # 拒绝不是报错：把拒绝当普通消息交回上下文，模型会换个思路
            print("\n[停止] 你没同意，代码一步没动。")
            reply = await agent.reply(
                UserMsg(name="user", content="刚才那几个方案我都不做，先别动文件。"),
            )
            print(f"<<< Buddy：{reply.get_text_content()}")
        else:
            # 把选中的方案写成一句话发回模型，由它动手
            print(f"\n[执行] 按「{option.label}」继续。")
            followup = await agent.reply(
                UserMsg(name="user", content=f"就按「{option.label}」这个方案做，其余别动。"),
            )
            print(f"<<< Buddy：{followup.get_text_content()}")


if __name__ == "__main__":
    asyncio.run(main())