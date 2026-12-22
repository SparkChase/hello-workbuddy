"""第 5 章｜装进一个工作区：把「边界」从校验代码挪到运行环境里。

比第 4 章多了三样东西：
  1. LocalWorkspace：给工具一个起点（workdir），并统一提供一套读写搜跑工具
  2. get_instructions()：环境说明不会自动进上下文，要手动拼进 system_prompt
  3. offloader=workspace：上下文装不下时，把原文卸载到工作区

注意：LocalWorkspace 是锚点不是笼子。它只定 shell 的起点，不做路径隔离；
真正要拦越界操作，得靠第 7 章的权限规则，或者换成 DockerWorkspace 这类沙箱。
"""

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionMode
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

API_KEY = os.getenv("OPENAI_API_KEY", "")
BASE_URL = os.getenv("OPENAI_BASE_URL", "")
MODEL_NAME = os.getenv("OPENAI_MODEL", "")

# 工作区目录用相对路径，落在本脚本旁边，换台机器也能跑
WORKDIR = "./sandbox"
BASE_DIR = Path(__file__).resolve().parent


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(api_key=API_KEY, base_url=BASE_URL or None),
        model=MODEL_NAME,
    )


def prepare_files() -> None:
    """在工作区里放两份材料，供 Agent 阅读。"""
    os.makedirs(WORKDIR, exist_ok=True)
    with open(os.path.join(WORKDIR, "README.md"), "w", encoding="utf-8") as f:
        f.write(
            "# 项目说明\n\n"
            "这是一个用于演示工作区的示例项目。\n"
            "它包含三个模块：采集、清洗、导出。\n"
            "目前采集模块已完成，清洗模块在开发中。\n",
        )
    with open(os.path.join(WORKDIR, "todo.txt"), "w", encoding="utf-8") as f:
        f.write("1. 完成清洗模块\n2. 补充单元测试\n3. 写导出文档\n")


def tree(path: str) -> str:
    """打印目录树，用来确认 Agent 真的写了文件。"""
    lines = []
    for root, dirs, files in os.walk(path):
        # 排个序，输出稳定；顺手跳过 Python 缓存目录
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        level = root.replace(path, "").count(os.sep)
        lines.append("  " * level + os.path.basename(root) + "/")
        for name in sorted(files):
            lines.append("  " * (level + 1) + name)
    return "\n".join(lines)


async def main() -> None:
    # 切到脚本所在目录：这样 README 里写的 `uv run python code/ch05/main.py`
    # 无论从哪个目录启动，工作区都固定落在 code/ch05/sandbox。
    os.chdir(BASE_DIR)
    prepare_files()

    # workspace 是异步上下文管理器：进入时初始化目录，退出时只关连接，不删文件
    async with LocalWorkspace(workdir=WORKDIR) as workspace:
        tools = await workspace.list_tools()
        print("=" * 70)
        print("工作区提供了这些工具：", [t.name for t in tools])
        print("=" * 70)

        instructions = await workspace.get_instructions()
        print(f"工作区还会自动写一段系统提示（共 {len(instructions)} 字符），开头是这样：")
        print("-" * 70)
        print(instructions[:260].strip() + " ……")
        print("-" * 70)
        print()

        agent = Agent(
            name="Buddy",
            system_prompt=(
                "你叫 Buddy，是一个文件管理助手。"
                "所有文件操作都必须在当前工作区内完成，不要访问工作区以外的路径。"
                "\n\n" + instructions  # 环境说明必须手动拼进来，Agent 不会自己读
            ),
            model=build_model(),
            toolkit=Toolkit(tools=tools),
            offloader=workspace,  # 上下文装不下时，原文卸载到这里
        )

        # 命令行脚本没有确认界面，工作区的写操作默认会停下来等人点头。
        # 先整体放行；第 7 章会把这件事重新管起来。
        agent.state.permission_context.mode = PermissionMode.BYPASS

        question = (
            "看一下工作区里有哪些文件，把 README 的内容总结成三行，"
            "然后写入 summary.md。"
        )
        print(f"[你] {question}\n")
        reply = await agent.reply(UserMsg(name="user", content=question))
        print(f"[Buddy] {reply.get_text_content()}\n")

    # 退出 async with 会调用 LocalWorkspace.close()：只关闭连接，不删除工作区文件
    print("=" * 70)
    print(f"工作区当前结构（{WORKDIR}）：")
    print(tree(WORKDIR))


if __name__ == "__main__":
    asyncio.run(main())