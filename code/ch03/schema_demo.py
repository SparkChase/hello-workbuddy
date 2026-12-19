"""第 3 章｜把普通函数翻译成工具说明书（不需要 API Key）。

模型看不见你的代码，它只看到一份 JSON Schema。
这个脚本就干一件事：把一个 Python 函数喂给 FunctionTool，
再把模型真正收到的那份说明书打印出来，顺带看三个写坏了的反例。
"""

import asyncio
import json

from agentscope.tool import FunctionTool, Toolkit


# ---------------------------------------------------------------------------
# 正例：类型注解 + docstring 分两段写（摘要段 + Args 段）
# ---------------------------------------------------------------------------
def count_text(text: str) -> str:
    """统计一段文本的字符数、中文字数与行数。

    Args:
        text: 需要统计的文本内容。
    """
    if not text:
        return "文本为空。"
    chinese = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    lines = text.count("\n") + 1
    return f"总字符数 {len(text)}，其中中文 {chinese} 个字，共 {lines} 行。"


# ---------------------------------------------------------------------------
# 正例 2：不带 Args 段，整段 docstring 都会成为 description
# 外加一个带默认值的参数，看它怎么不进 required
# ---------------------------------------------------------------------------
def get_current_time(fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """获取当前的日期和时间。

    当用户问"现在几点""今天几号""星期几"时，必须调用本工具。
    你无法感知真实时间，不要凭记忆回答。
    """
    return "2026-01-01 00:00:00"


def pad_text(text: str, width: int = 10) -> str:
    """把一段文本右侧补空格到指定宽度。

    Args:
        text: 原始文本。
        width: 目标宽度，默认 10。
    """
    return text.ljust(width)


# ---------------------------------------------------------------------------
# 反例 1：忘了写类型注解
# ---------------------------------------------------------------------------
def bad_no_annotation(text):
    """统计文本字数。"""
    return str(len(text))


# ---------------------------------------------------------------------------
# 反例 2：docstring 只写了个函数名，没说什么时候该用
# ---------------------------------------------------------------------------
def bad_lazy_doc(text: str) -> str:
    """统计文本。"""
    return str(len(text))


async def show(title: str, func) -> None:
    """给一个函数，打印它变成的 schema。"""
    tool = FunctionTool(func)
    schema = (await Toolkit(tools=[tool]).get_tool_schemas())[0]
    print(f"--- {title} " + "-" * (60 - len(title)))
    print(json.dumps(schema, ensure_ascii=False, indent=2))
    print()


async def main() -> None:
    await show("正例：count_text（有 Args 段）", count_text)
    await show("正例：get_current_time（无 Args 段）", get_current_time)
    await show("正例：pad_text（参数带默认值）", pad_text)
    await show("反例 1：没有类型注解", bad_no_annotation)
    await show("反例 2：docstring 敷衍", bad_lazy_doc)


if __name__ == "__main__":
    asyncio.run(main())