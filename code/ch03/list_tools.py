"""第 3 章｜打印"模型眼里的世界"（不需要 API Key）。

Agent 每次发请求前，都会把 Toolkit 里的工具翻译成 JSON Schema 附上去。
这个脚本就把它原样打出来：五个工具，各有什么参数。
"""

import asyncio
import json

from tools import build_toolkit

from agentscope.tool import Toolkit


async def main() -> None:
    toolkit: Toolkit = build_toolkit()
    schemas = await toolkit.get_tool_schemas()

    print("=" * 62)
    print(f"模型能看到的工具清单（共 {len(schemas)} 个）")
    print("=" * 62)
    for schema in schemas:
        fn = schema.get("function", schema)
        params = fn.get("parameters", {}).get("properties", {})
        # 摘要只截第一行；模型看到的是整段 description
        first_line = (fn.get("description") or "").splitlines()[0]
        print(f"· {fn.get('name')}")
        print(f"  描述：{first_line}")
        print(f"  参数：{list(params.keys()) or '无'}")

    print()
    print("-" * 62)
    print("第一个工具的原始 JSON（这才是真正发出去的东西）")
    print("-" * 62)
    print(json.dumps(schemas[0], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())