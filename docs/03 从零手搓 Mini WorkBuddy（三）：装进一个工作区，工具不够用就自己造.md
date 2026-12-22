---
title: 从零手搓 Mini WorkBuddy（三）：装进一个工作区，工具不够用就自己造
description: 接着上一篇做第 5、6 章：用 LocalWorkspace 给工具划一块地，分清「锚点」和「笼子」；再用 FunctionTool 与 ToolBase 两条路自己造工具，把 Pydantic 参数、流式返回和权限自检串起来，最后记下这两章的一点感想。
tags:
  - Agent
  - AgentScope
  - Mini-Work-Buddy
  - Python
  - 口播稿
categories:
  - Agent
abbrlink: 7d4e0a9b
date: 2026-12-22 22:10:00
updated: 2026-12-22 22:10:00
---

上一篇结束时，Buddy 已经能调工具、能转 ReAct 循环，甚至能写脚本再自己跑起来。但它干活的地方还是整台电脑：`Read` 收到一个绝对路径照读不误，`Bash` 里一句 `cd /` 就出去了。给它一双手之后，下一个问题自然是——**这双手该在哪块地里动？**

第 5 章用 `LocalWorkspace` 把工具收进一个工作区，第 6 章解决另一头的问题：内置工具只会读、写、搜、跑命令，不懂业务，所以得自己造工具。

代码已经推进到 `code/ch05/` 和 `code/ch06/`。下面照旧用大白话，把这两章学了什么、真实跑出来什么样、哪里容易写错捋一遍，最后再写一点自己的感想。

<!-- more -->

## 一、第 5 章：给 Agent 划一块地

### 1. 先把上一章的两个 bug 摆在桌上

上一篇讲 `safe_path` 时，其实埋了两个问题。

**第一个是 `Bash`。** 它收的不是路径，是一整条命令。`cd /`、`cat /etc/passwd` 都只是字符串，按路径校验的那套办法对它完全无效。

**第二个是每个工具都得自己拦一遍。** `Read`、`Write`、`Edit`、`Glob`、`Grep`，只要漏掉一个，bug 就出在哪个身上。像给每个房间单独装一把锁，总有一间忘了装。

第 5 章换了个思路：不再让每个工具各自做校验，而是**先划一块地，再让工具都在这块地里跑**。边界不再写在每个工具里，而落在工具运行的环境上。

不过这里要先打个预防针：`LocalWorkspace` 是一个轻量实现，它**不是安全沙箱**。这一章先把它用明白，同时也要把它的局限看清楚。

### 2. Workspace 不是「一个文件夹」，是运行环境

在 AgentScope 里，`Workspace` 提供四样东西：

| 提供什么 | 落在哪 | 作用 |
|---|---|---|
| 工具 | `Toolkit` | 按当前平台给一套读写搜跑工具，都绑在同一个后端上 |
| 技能 | `skills/` | 放 Markdown 指令集，按需查阅（后续章节） |
| 卸载 | `sessions/` | 上下文装不下时，把原文落到这里，需要时再翻 |
| 提示 | `get_instructions()` | 自动生成的环境说明，要手动拼进 `system_prompt` |

拿工具的用法来说，前几章还在手写 `Read()`、`Write()`、`Bash()`，到了工作区，这一步被统一了：

```python
async with LocalWorkspace(workdir="./sandbox") as workspace:
    tools = await workspace.list_tools()
    instructions = await workspace.get_instructions()

    agent = Agent(
        name="Buddy",
        system_prompt=(
            "你叫 Buddy，是一个文件管理助手。"
            "所有文件操作都必须在当前工作区内完成，不要访问工作区以外的路径。"
            "\n\n" + instructions
        ),
        model=build_model(),
        toolkit=Toolkit(tools=tools),
        offloader=workspace,
    )
```

四处关键代码，逐条说。

**`async with LocalWorkspace(...)`**：工作区是异步上下文管理器。进入时会建出 `skills/`（里面带一个 `.seed` 目录），`data/` 和 `sessions/` 这时还没有；退出时只关闭连接，`workdir` 里的文件留在原地。

**`await workspace.list_tools()`**：异步方法，要 `await` 之后才拿到工具列表。我在 macOS 上实跑拿到的是：

```text
['Bash', 'Edit', 'Glob', 'Grep', 'Read', 'Write']
```

Windows 上则是 `PowerShell` 替代 `Bash`。同一份代码跨平台可用，这是工作区抽象直接带来的好处。

**`await workspace.get_instructions()`**：返回自动生成的环境说明，约 3000 字符。实跑这次是 2953 字符，开头把绝对路径写了进去：

```text
<workspace>You have access to a local workspace at /Users/xxx/demo/helloWorkbuddy/code/ch05/sandbox with the following structure:
```

**`offloader=workspace`**：把工作区当作上下文溢出口。现在对话很短还看不出效果，等聊到上下文装不下时，被挤出去的原文就会落到工作区里。

这里有个容易漏的点：**`instructions` 必须手动拼进 `system_prompt`。** `Agent` 不会自己去读工作区的说明。漏了这一步，模型不知道工作区有哪些目录约定，很可能在根目录下乱建文件。模型不会自动看见你的文件系统，你告诉它什么，它的世界就有多大。

### 3. 锚点，不是笼子

这是第 5 章最需要记住的一句话。

`LocalWorkspace` 对边界其实只做了一件事：**给工具一个锚点**。shell 在这个目录里启动，相对路径从这里算。所以模型敲 `ls`、敲 `python fizz.py`，看见的确实是工作区里的东西。

但它对 `Read`/`Write` 无效。这两个工具收的是绝对路径，传一个 `README.md` 过去，它会回你 `file_path must be an absolute path`；反过来，传一个工作区外的绝对路径，它也照开不误。

权限系统也有一层边界，但它认的「工作目录」是进程当前目录加上 `working_directories` 里登记过的路径，**不是** `LocalWorkspace` 的 `workdir`。`workdir` 恰好落在进程目录下面时看起来一样，一旦挪到别处，权限系统不会跟着搬。而且在 `DEFAULT` 模式下，写操作不分内外都要问；只有 `ACCEPT_EDITS` 会区别对待。

一层定起点，一层定要不要问你一声。两层都拦不住越界路径，笼子不在这儿。

| 想拦的 | 本地这层 | 真正靠什么 |
|---|---|---|
| 相对路径（`ls`、`python fizz.py`） | 天然落在工作区，不用拦 | 锚点 |
| shell 里的 `cd /`、`cat /etc/passwd` | 拦不住 | 容器 |
| `Read` 传绝对路径 | 拦不住，工具照开 | deny 规则（第 7 章） |

回到上一节的两个 bug：第二个换了个形态，工具入口统一到工作区了，将来加约束可以只改后端这一处；但本地后端本身不做边界检查，所以这不等于已经拦住了。第一个 bug 仍然没解决，`LocalWorkspace` 这一层做不到。

示例代码里还顺手把权限模式设成了 `BYPASS`。命令行脚本没有确认界面，不设这一句，第一次写文件就会停在「等人点头」上。先让它跑通，第 7 章再把这件事收回来。

工作区有好几种后端，从本地目录到容器沙箱都有，接口基本一致，换后端不必改 Agent 代码。这也是抽象的价值：**选哪种后端，取决于你不信任模型到什么程度。** `LocalWorkspace` 适合本地开发和教学，快、直观，生成的文件还能直接用编辑器打开；但只要 Agent 会接收来自他人的输入，就该换成管控更强的隔离环境。道理很简单：容器里 `rm -rf /` 只是删掉一个容器，本机上 `rm -rf /` 是另一回事。

### 4. 先读后写：把约束写进工具行为

第 3 章提过 `Write` 的「先读后写」规则，到这里能说清它的价值了。

设想工作区里有一份 `config.yaml`，模型要「把数据库地址改成新地址」。没有这条规则，它可能直接 `Write` 一份全新的 `config.yaml`，里面只有数据库地址，其余配置全没了。它不一定是有意破坏，很可能只是没看过原文，以为文件里只有地址。

有了「先读后写」，`Write` 会失败，模型收到「文件已存在但未读取」，于是先 `Read` 看到全部配置，再用 `Edit` 做精确替换。

**约束落在机制上，比落在提示词里可靠。** 这和上一篇那句「能用配置解决的，不要用提示词解决」是同一个道理。

### 5. 实跑与三个常见错误

完整代码在 `code/ch05/main.py`。先在工作区里放好 `README.md` 和 `todo.txt`，再让 Buddy 读 README、总结三行并写入 `summary.md`。实跑输出（模型措辞每次会不同）：

```text
======================================================================
工作区提供了这些工具： ['Bash', 'Edit', 'Glob', 'Grep', 'Read', 'Write']
======================================================================
工作区还会自动写一段系统提示（共 2953 字符），开头是这样：
----------------------------------------------------------------------
<workspace>You have access to a local workspace at /Users/xxx/demo/helloWorkbuddy/code/ch05/sandbox with the following structure:
----------------------------------------------------------------------

[你] 看一下工作区里有哪些文件，把 README 的内容总结成三行，然后写入 summary.md。

[Buddy] summary.md 已创建，大小 170 字节，内容就是上述三行总结。
...

======================================================================
工作区当前结构（./sandbox）：
sandbox/
  README.md
  summary.md
  todo.txt
  skills/
    .seed/
```

`summary.md` 是模型自己创建的，`skills/` 是进入工作区时建的。退出 `async with` 后它们都还在——工作区是持久化的。退出时调用的是 `LocalWorkspace.close()`，只关闭连接；真正会删文件的是另一个方法 `reset()`，它清掉 `skills/`、`sessions/`、`data/` 等目录。

三个容易犯的错误：

1. **忘了 `await`。** `tools = workspace.list_tools()` 拿到的是协程对象，接下来会看到 `'coroutine' object is not iterable`。`list_tools()`、`get_instructions()`、`get_tool_schemas()` 都是异步方法。
2. **把工作区当成安全边界。** `LocalWorkspace` 只给锚点，不校验路径、不隔离进程。真正的隔离要容器，第 7 章的权限规则能拦「要不要做」，但也拦不住「能不能做到」。
3. **`workdir` 写绝对路径。** 换台机器就废了。除非确定部署环境固定，否则用相对路径或从环境变量读。

## 二、第 6 章：工具不够用就自己造

### 1. 什么时候值得做成工具

前几章用的都是内置工具：读文件、写文件、改文件、搜索、跑命令。它们只做通用操作，不懂你的业务。

真实需求往往长这样：查内部订单、按公司规则算报价、调内部 HTTP 接口。内置工具里没有这些，框架也不会给，因为它不知道你的业务长什么样。

那让模型自己写脚本行不行？行，但只适合一种情况：**这个动作只做一次**。跑完就扔，没人复用，也没人回头看它当时怎么写的。

要重复用就不一样了。同一个查订单的动作，今天 `requests`，明天 `httpx`，后天 `curl` 加管道，十次调用十份实现，字段名、超时、错误处理各不相同。真出错的时候，你手上没有一份标准实现可以对照。

做成工具，换来两件东西：

- **一份标准实现。** 参数定义在 schema 里，模型漏传必填项时，错误会在函数真正开始干活前作为工具结果回给模型，并说清错在哪；类型不对时，用 Pydantic 定义参数的工具也会在入口拦住。
- **一套配套能力。** 进度流、结果截断、并发标记、调用日志、权限判定，这些都是框架围着「工具」这个抽象做的，重写脚本都得自己再实现一遍。

所以判断标准不是「能不能做到」，而是**「要不要重复做」**。一次性、只读、几分钟跑完的，让模型现写脚本；要反复用、要给别人用、要审计的，才值得做成工具。

### 2. 两种写法怎么选

| | `FunctionTool` | 继承 `ToolBase` |
|---|---|---|
| 代码量 | 一个函数 | 一个类，实现 `check_permissions` 和 `call` |
| 参数定义 | 从类型注解和 docstring 自动推导 | 自己定义，通常写成 Pydantic 模型 |
| 返回值 | 字符串，也可返回 `ToolChunk` 或生成器 | `ToolChunk` 或生成器，可以分多块返回 |
| 只读标记 | 构造时传 `is_read_only` | 在 `__init__` 里赋值 |
| 权限逻辑 | 默认要用户确认，可传 `permission` 覆盖 | 自己实现 `check_permissions` |
| 适合 | 纯计算、查表、调接口 | 耗时长、要报进度、要精细控制权限 |

怎么选，问三个问题：会不会跑超过两秒？会不会产生副作用？要不要向用户报进度？有一个「是」就用 `ToolBase`，三个都是「否」用 `FunctionTool`。

### 3. 写法一：一个函数就是一个工具

最省事的一种。写个普通函数，配上类型注解和 docstring，包一层 `FunctionTool` 就是工具：

```python
def word_frequency(text: str, top_n: int = 5) -> str:
    """统计一段文本里出现频率最高的词。

    Args:
        text: 待统计的文本。
        top_n: 返回前几名，默认 5。
    """
    import re
    from collections import Counter

    words = re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z]{3,}", text.lower())
    if not words:
        return "没有统计到有效的词。"
    counter = Counter(words).most_common(max(1, min(top_n, 20)))
    return "、".join(f"{w}×{c}" for w, c in counter)


toolkit = Toolkit(tools=[FunctionTool(word_frequency, is_read_only=True)])
```

第 3 章那张对照表在这儿照样成立：函数名变 `name`，docstring 摘要变 `description`，`Args:` 下的说明变参数描述，JSON 一个字都不用写。生成的 schema 里，`required` 只有 `text`，`top_n` 带着默认值 `5`。

`is_read_only=True` 得写。函数工具默认要用户确认，一个纯统计的函数每调一次弹一次确认框，没人受得了。但要注意，这个参数**只是声明**：它在告诉框架「这次调用不改任何东西」，框架不校验，只是相信你。标错了不会报错，只会静默放行——第 6 节会讲后果。

### 4. 写法二：继承 `ToolBase`

要校验参数、要报进度、要自己决定这次该不该问用户，就用类。

#### （1）先用 Pydantic 把参数定清楚

工具的参数最终就是一份 JSON Schema。手写也行，从 Pydantic 模型生成更省事，也不容易漏。`code/ch06/schema_demo.py` 不联网、不要 API key，实跑输出：

```text
--- 1. 生成 JSON Schema
{
  "description": "生成报告的参数。",
  "properties": {
    "topic": {
      "description": "报告主题，例如「本周工作」",
      "title": "Topic",
      "type": "string"
    },
    "sections": {
      "description": "报告的章节名列表，按顺序输出",
      "items": { "type": "string" },
      "title": "Sections",
      "type": "array"
    },
    "style": {
      "default": "markdown",
      "description": "输出格式，可选 markdown 或 plain",
      "title": "Style",
      "type": "string"
    }
  },
  "required": ["topic"],
  "title": "ReportInput",
  "type": "object"
}

--- 2. 只传必填项，其余走默认值
topic='本周工作' sections=[] style='markdown'

--- 3. 漏传必填项，校验在干活之前拦下来
1 validation error for ReportInput
topic
  Field required [type=missing, input_value={'sections': ['进展']}, input_type=dict]
```

三处值得停一下：

1. **schema 里没有一行是手写的。** `type` 来自注解，`description` 来自 `Field`，最外层那句「生成报告的参数。」来自类 docstring，也会一起发出去。
2. **`sections` 的默认值没进 schema。** `default_factory` 是运行时才生成的值，Pydantic 不会把它写进 schema；`style` 的 `default="markdown"` 是固定值，就照原样进了 schema。
3. **校验发生在业务逻辑之前。** 漏传必填项时，活儿还没开始就被拦住，报错里带着字段名和传进来的值。模型拿到这条错误，能自己改参数重试。

所以参数描述要写到点上。「报告主题」模型只能猜，「报告主题，例如『本周工作』」它就知道往哪个方向填。格式和取值范围也写进去：日期写「格式 YYYY-MM-DD」，枚举写「可选 markdown 或 plain」。模型看不到你的 Python 代码，它收到的只有这段 JSON。

#### （2）一个完整工具类的五件事

`code/ch06/tool_demo.py` 里的 `ReportBuilder` 完整演示了继承 `ToolBase` 的写法。`__init__` 里五个属性，每个定一件事：

| 属性 | 作用 | 漏了会怎样 |
|---|---|---|
| `name` | 模型调用时用的名字 | 生成 schema 时报错 |
| `description` | 模型判断「什么时候该用它」的全部依据 | 生成 schema 时报错 |
| `input_schema` | 参数定义 | 生成 schema 时报错 |
| `is_read_only` | 决定要不要走权限判定 | 装配得过，权限判定时才报错 |
| `is_concurrency_safe` | 允许被同时调用多次 | 装配得过，第一次调用才报错 |

`ToolBase` 里它们是类型注解，不是赋值，没有默认值可依赖，漏了都会报错，只是报错时机不同。

`description` 那三句是三条不同的信息：

- 第一句说**做什么**：把章节名列表拼成报告骨架；
- 第二句说**什么时候用**：用户要报告、提纲时；
- 第三句说**边界**：只生成骨架，不写文件。

最后一句最容易漏，也最容易出事。漏了，模型会以为工具已经把文件写好了，回头跟你说「已保存」。

工具内部抛错也一样。`raise ValueError("文件不存在")` 模型无从下手；写成 `raise ValueError("文件不存在。路径 docs/README.md，可用 Glob 查找目录")`，它就知道下一步。**错误信息会进上下文，是写给模型看的，不是只给日志看的。**

`check_permissions` 必须实现，返回三种行为之一：只读返回 `ALLOW`，有副作用返回 `ASK` 等用户点确认，敏感操作返回 `DENY`。它是抽象方法，不实现的话子类连实例化都过不去。

#### （3）`call` 可以边跑边报进度

`call` 返回一个 `ToolChunk` 就结束，也可以 `yield` 多个，中途的块用来报进度：

```python
async def call(self, **kwargs):
    args = ReportInput(**kwargs)
    ...
    # 第一块，告诉界面开始了
    yield ToolChunk(
        content=[TextBlock(text=f"正在生成 {len(args.sections)} 个章节…")],
        state="running",
        is_last=False,
    )

    await asyncio.sleep(0.05)

    # 最后一块，结果
    yield ToolChunk(
        content=[TextBlock(text="\n".join(lines))],
        state="success",
        is_last=True,
    )
```

常用字段三个：

| 字段 | 作用 |
|---|---|
| `content` | 内容块列表，可以放文本，也可以放图片 |
| `state` | `running` / `success` / `error`，另有 `interrupted` / `denied` |
| `is_last` | 是不是最后一块 |

开头那块 `state` 写 `running`、`is_last` 写 `False`，意思是「活儿已经开始了，结果还没到」。界面据此就能先把进度显示出来，而不是干等。耗时的工具值得拆成多块，用户看到的是「正在生成 2 个章节…」，而不是转圈图标空转十秒。

### 5. 挂到 Agent 上，让模型自己挑

两个工具写好后，挂上去只差这一步：

```python
def build_toolkit() -> Toolkit:
    return Toolkit(
        tools=[
            FunctionTool(word_frequency, is_read_only=True),
            ReportBuilder(),
        ],
    )
```

`Toolkit(tools=[...])` 里每一项都会被转成 schema 发给模型，函数工具和类工具一样对待。`code/ch06/main.py` 先打印工具清单自检，再问一句「帮我搭一份本周工作的报告提纲，包含进展、问题、下周计划三部分」。实跑输出：

```text
======================================================================
当前挂上的工具
  · word_frequency
  · build_report
======================================================================

[你] 帮我搭一份「本周工作」的报告提纲，包含进展、问题、下周计划三部分。

[Buddy] 报告提纲已经搭好：

# 本周工作

## 1. 进展
## 2. 问题
## 3. 下周计划

接下来，你可以在每个章节下面填写具体内容；如果需要调整章节顺序或增删章节，告诉我即可。

======================================================================
这一轮模型实际做了什么（按时间顺序）
  -> build_report {"sections": ["进展", "问题", "下周计划"], "topic": "本周工作"}
  <- [success] 正在生成 3 个章节…# 本周工作  ## 1. 进展  ## 2. 问题  ## 3. 下周计划
======================================================================
```

三段各看一处：

- 开头那个框是跑模型之前的自检：两个工具都在，装配没出问题；
- 中间 `[Buddy]` 是模型最后说的话，它拿着 `build_report` 的输出补了一句说明；
- 最后那块轨迹才是这一章最该看的东西。

没有轨迹，你只看到模型吐出一段提纲，分不清那是它自己编的还是你的代码生成的。有了 `-> build_report` 和后面那串参数，证据就齐了。轨迹读的是 `agent.state.context`：

```python
def print_trace(state: AgentState) -> None:
    for msg in state.context:
        for block in msg.content:
            if block.type == "tool_call":
                print(f"  -> {block.name} {block.input}")
            elif block.type == "tool_result":
                text = block_text(block.output).replace("\n", " ")
                print(f"  <- [{block.state}] {text[:100]}")
```

想验默认值的作用，把 `ReportInput` 里 `style` 的 `default` 改成 `"plain"` 再跑一遍，输出就从 `## 1. 进展` 变成 `1. 进展`。提示词一个字没改，行为变了，因为参数定义变了。

### 6. 先单独跑通，再交给模型

`tool_demo.py` 不经过模型，直接把工具跑一遍：

```text
--- 1. 工具的基本信息
name        = build_report
is_read_only= True
params      = ['topic', 'sections', 'style']

--- 2. 问一句权限
behavior = PermissionBehavior.ALLOW
message  = build_report 是只读工具，自动放行。

--- 3. 真正调用，逐块看返回
[running] is_last=False
正在生成 2 个章节…
[success] is_last=True
# 本周工作

## 1. 进展

## 2. 问题
```

这是写工具该有的顺序。反过来就麻烦了：工具自己还有 bug，你却去调模型，结果就在「模型为什么调不明白」和「工具为什么返回错」之间来回兜圈子，两头看着都像有问题。**工具能脱离模型单独跑，是它最大的好处之一，别浪费。** `word_frequency` 也一样，一句 `print(word_frequency("工作 工作 进展 进展 进展 计划"))` 就能验。

### 7. 四个容易踩的坑

**1. `check_permissions` 的参数不能只写 `**kwargs`。** 框架调它时按位置传两个参数，源码里就是 `tool.check_permissions(tool_input, self.context)`。只写 `**_kwargs`，一个位置参数都接不住，一被问权限就报 `takes 1 positional argument but 3 were given`。`*_args, **_kwargs` 是能跑通的最省事写法；哪天要按参数判断，换成 `tool_input, context` 就行。

**2. `is_read_only` 是运行时行为，不是注释。** 标 `True` 但实际会写文件，用户不会收到任何提示。因为权限引擎有一条快速通道：`is_read_only` 为 `True` 时直接返回 `ALLOW`，你写的 `check_permissions` 根本不会被调用。所以这个字段决定的不是「判定结果」，是「要不要判定」。反过来说，一个工具需要停下来问用户，`is_read_only` 就必须是 `False`，否则那个 `ASK` 永远发不出去。顺序上，deny 规则排在快速通道前面，所以写死的 deny 仍然拦得住只读工具。

**3. `call` 必须写 `async`。** 少写 `async` 的话，`ToolBase.__call__` 会先判断 `inspect.isasyncgenfunction(self.call)`，认不出来就把返回值 `await` 一下；普通函数返回的是生成器，`await` 它会报 `object generator can't be used in 'await' expression`。

**4. 忘记 `super().__init__()`。** 这个不会当场报错，框架用 `getattr(self, "_middlewares", [])` 兜了底，工具照样跑。代价在以后：`ToolBase.__init__` 唯一的职责就是初始化中间件链，跳过它，以后给这个工具挂日志、挂超时、挂审计全都会静默失效，而且不报错。**当时不报的错，将来最难查。**

### 8. 第 6 章小结

- 只做一次的活让模型现写脚本，要重复用的才做成工具；
- 两秒以内、无副作用、不用报进度，用 `FunctionTool`，否则继承 `ToolBase`；
- `ToolBase` 子类的 `__init__` 里几个属性定行为，`check_permissions` 和 `call` 定执行；
- `check_permissions` 参数按位置传入，用 `*_args` 接；
- `call` 写成 `async` 生成器，可以分块报进度；
- `is_read_only=True` 会绕过 `check_permissions` 直接放行；
- 工具先脱离模型单独测，再交给模型；
- 模型到底调没调你的函数，回放 `agent.state.context` 就能看见。

## 三、复盘与一点感想

到这两章结束，`hello-workbuddy` 新增的东西是：

| 路径 | 内容 |
|---|---|
| `code/ch05/main.py` | LocalWorkspace 工作区：工具清单、环境说明、offloader、目录树验证 |
| `code/ch06/schema_demo.py` | Pydantic 生成参数 JSON Schema，含默认值与校验报错（不花额度） |
| `code/ch06/tool_demo.py` | 继承 ToolBase 的完整工具，脱离模型逐块运行（不花额度） |
| `code/ch06/main.py` | 函数工具 + 类工具一起挂上 Agent，实跑并回放调用轨迹 |

如果只看代码量，这两章都不大：一个工作区脚本加几个工具定义就结束了。但写下来之后，我自己最有感触的是下面几件事。

**第一，约束要放在最靠近执行的那一层。** 这两章反复在讲同一件事：提示词写十遍「不要访问工作区以外的文件」，不如弄清工具运行在哪；`safe_path` 在每个工具外面裹一层校验，不如 `Write` 自带的「先读后写」。提示词管的是模型**想不想**那么做，工具行为和环境管的是它**能不能**那么做。我以前写东西习惯先堆一大段规则，现在会更先问一句：这件事有没有机制可以兜底？没有机制兜底的规则，只是一厢情愿。

**第二，`description` 是写给模型看的接口文档，报错也是。** 第 6 章对 `description` 的三段式要求——做什么、什么时候用、边界在哪——让我重新理解了「工具描述」：它不是给人看的注释，而是模型做选择的唯一依据。同样，参数校验报错和工具内部异常都会回到上下文里，成为模型的下一轮输入。**与其让模型猜，不如把话说完整。**

**第三，先控制变量，再调模型。** `tool_demo.py` 脱离模型单独跑工具，看似多写了一个脚本，实际上省掉了后续大量的排错猜疑。这个习惯和上一篇的 `concurrency_demo.py` 是一脉相承的：想验证哪个开关起作用，就把其他变量固定住，改一点、看输出变化。跟着教程敲一遍只能算「知道」，亲手改一点再对照输出，才算真的摸到了它的边界。

**第四，认清一个组件「不负责什么」，比记住它「负责什么」更重要。** `LocalWorkspace` 名字里带着 Workspace，很容易让人以为它已经把模型关起来了。真跑一遍、看看它的拦截边界，才发现它只是锚点：相对路径天然落在里面，绝对路径和 shell 命令照样能绕出去。知道了它不管什么，才知道下一章为什么需要权限规则，也才知道什么时候真的该上容器。框架的 API 会过时，这种对边界和层次的判断大概能留得更久一点。

当然，问题也一路被推到了下一章：工具写了 `check_permissions`，但前两章基本只返回了 `ALLOW`；脚本里还把权限模式设成了 `BYPASS`。如果一个工具真的会删文件、真的会跑一条危险命令，谁来拦？拦下来之后对话还能不能继续？第 7 章会去掉那句 `BYPASS`，把权限规则和人的确认真正接进来。

专栏还在继续，下一篇接着往下搓。