---
title: 从零手搓 Mini WorkBuddy（四）：先停下来问一句，再把选择权交出去
description: 接着上一篇做第 7、8 章：用权限模式 × 规则 × 工具自检搭一道工具执行前的闸机，靠 REQUIRE_USER_CONFIRM 暂停、用 reply_id 续跑；再让模型用 structured_schema 把几种做法摆成菜单，选方案和批准执行分成两道关。最后记下这两章的一点感想。
tags:
  - Agent
  - AgentScope
  - Mini-Work-Buddy
  - Python
  - 口播稿
categories:
  - Agent
abbrlink: 3f9a2c71
date: 2026-12-25 11:00:00
updated: 2026-12-25 11:00:00
---

上一篇结束时，Buddy 已经能在一套工作区里读写搜跑，还能自己造工具。但有两件事一直悬着：一是脚本里那句 `PermissionMode.BYPASS`，等于把闸机抬起来焊死；二是工具里写的 `check_permissions` 基本只返回了 `ALLOW`。真要有把 `rm -rf` 摆在那儿，没人拦，也没人问。

第 7 章把这道闸机装回来，解决"许不许"的问题；第 8 章解决另一半——模型拿不准"做什么"的时候，别自己猜，把几种做法摆出来让你点一个。

代码已经推进到 `code/ch07/` 和 `code/ch08/`。照旧，用大白话把这两章学了什么、实跑什么样、哪里容易写错捋一遍，最后写一点自己的感想。

<!-- more -->

## 一、第 7 章：别让它乱删东西

### 1. 先看第 5 章留下的那个口子

第 5 章给工具划了工作区，但那一层只是**锚点**：shell 从这个目录起步，相对路径从这儿算。它不校验路径也不隔离进程，`Read` 里填个绝对路径照样能打开，`Bash` 里一句 `cd /` 就出去了。

更要紧的是，为了让命令行脚本跑通，示例里留了这么一行：

```python
agent.state.permission_context.mode = PermissionMode.BYPASS
```

这一行等于把闸机抬起来焊死，整条链路上没有任何一处问过你。这一章第一件事，就是把它改回 `DEFAULT`。

为什么这件事不能交给工作区、不能交给工具自己、也不能交给一条写死的规则？因为判定要看三样东西：**这次动的是什么、动在哪里、此刻有没有人能应答**。这三样散在工作区、工具、规则和调用它的程序手里，谁手里都不全。所以判定得单独拎出来做，还得配一个能停下来等人的位置。

这一章的机制一句话讲完：**工具执行前先判定，需要确认就暂停整轮，等你答复再接着跑。**

### 2. 模式与规则：大前提和例外

框架没把"该多严"压成一个开关，而是先拆成两处：

- **模式（mode）**：大前提，一次设好，整轮生效，只有五个取值，管的是"整体该多严"。
- **规则（rule）**：具体的例外，一条盯一类动作。"以后 `npm install` 都别问我了"就是一条规则。

规则的优先级高于模式，模式只兜底。

`code/ch07/probe_modes.py` 是这一章的离线对照表，不需要模型也不需要 API key，直接调 `PermissionEngine` 看判定结果。先跑第一段：

```bash
uv run python code/ch07/probe_modes.py
```

```text
--- 1. 同一套默认设置，三件事三个答案
  读一下 readme.md -> allow  immune=False
  改一下 notes.md -> ask  immune=False
  往 ~/.bashrc 追加一行 -> ask  immune=True
  补一条 Bash 全放行规则，再问第三件
  往 ~/.bashrc 追加一行 -> ask  immune=True   规则没盖住
```

读文件，放行；改文件，哪怕就在工作区里也要问；写系统配置，问得最坚决，补一条 Bash 全放行规则也盖不住。最后那个 `immune` 是下一节的主题。

同一个脚本的第二段把五种模式 × 三类命令打成了表：

```text
--- 2. 五种模式 × 三类命令
mode          command                 decision  immune   reason
----------------------------------------------------------------------------------------------------
default       ls -la                  allow     False    Permission granted for Bash (read-on
default       rm -rf /                ask       True     Permission required: Command contain
default       echo hi >> ~/.bashrc    ask       True     Permission required: Bash command op

accept_edits  ls -la                  allow     False    Permission granted for Bash (read-on
accept_edits  rm -rf /                ask       True     Permission required: Command contain
accept_edits  echo hi >> ~/.bashrc    ask       True     Permission required: Bash command op

explore       ls -la                  allow     False    Permission granted for Bash (read-on
explore       rm -rf /                deny      False    Permission denied for Bash (explore
explore       echo hi >> ~/.bashrc    deny      False    Permission denied for Bash (explore

bypass        ls -la                  allow     False    Permission granted for Bash (read-on
bypass        rm -rf /                allow     False    Permission granted for Bash (bypass
bypass        echo hi >> ~/.bashrc    allow     False    Permission granted for Bash (bypass

dont_ask      ls -la                  allow     False    Permission granted for Bash (read-on
dont_ask      rm -rf /                deny      False    Permission denied for Bash (dont_ask
dont_ask      echo hi >> ~/.bashrc    deny      False    Permission denied for Bash (dont_ask
```

整理成表就是下面这样：

表 7-1　五种权限模式

| 模式 | 只读 | 工作区内写 | 工作区外写 | 高危命令（`rm -rf /`） | 适用 |
|---|---|---|---|---|---|
| `DEFAULT` | 放行 | 询问 | 询问 | 询问，allow 规则盖不住 | 日常交互 |
| `ACCEPT_EDITS` | 放行 | 放行 | 询问 | 询问，allow 规则盖不住 | 你正盯着改代码 |
| `EXPLORE` | 放行 | 拒绝 | 拒绝 | 拒绝 | 只想让它读 |
| `BYPASS` | 放行 | 放行 | 放行 | 放行 | 一次性容器 / 沙箱 |
| `DONT_ASK` | 放行 | 放行 | 拒绝 | 拒绝 | 定时任务、后台跑 |

有三条容易看错：

- **`DEFAULT` 下，在工作区内写也要问。** 工作区不是安全边界，别指望"在里面就没事"。
- **无人值守要用 `DONT_ASK`，不是 `BYPASS`。** 前者在没人应答时把本该问的默认判成拒绝，工作区内的写仍自动放行；后者把该问的一律放行。半夜没人回答时，这两个选择的后果正好相反。
- **`EXPLORE` 不查 allow 规则。** 你配的 allow 规则也不能把只读保证让渡出去。另外 `ls`、`cat`、`git status` 这类一眼能看出只读的命令，只要没有 deny 或 ask 规则命中，在任何模式下都直接放行。

### 3. 判定顺序：谁能被豁免，谁不能

判定的顺序不是"先看模式"，模式排在最后一位。

1. deny 规则命中 → 拒绝
2. ask 规则命中 → 询问
3. 只读调用 → 放行（快通道）
4. 工具自己的 `check_permissions()`
5. allow 规则命中 → 放行
6. 模式默认值

前两步先看 deny、ask 规则，等于先听人话；第三步给只读调用开快通道，省掉后面三步；第四步把发言权还给工具；最后两步才轮到 allow 规则和模式兜底。deny 排第一、allow 排第五，中间夹着工具自检，这个位置关系本身就是设计。

第 4 步返回的判定可以带一个 `bypass_immune` 标记，意思是"这条判定不接受豁免"。`Bash` 会在五种情况下打上这个标记：命令里有 `$(...)` 这样的动态展开、命中危险命令模式、用 `sed` 就地改敏感文件、目标路径落在敏感目录、`rm` 的目标是系统关键路径。

于是你写一条规则，想给 `rm -rf` 发张通行证：

```python
engine.add_rule(PermissionRule(
    tool_name="Bash", rule_content="rm -rf",
    behavior=PermissionBehavior.ALLOW, source="user",
))
```

结果不管用，还是同一个脚本的第 3 段：

```text
--- 3. 规则能不能盖住安全拦截
已写入 allow 规则：Bash / rm -rf
  rm -rf /           -> ask   immune=True　Permission required: Command contains da
  rm -rf ./build     -> ask   immune=True　Permission required: Command contains da
  ls -la             -> deny  （deny 规则压过只读快通道）
  Write default       -> ask   Permission required for Write
  Write accept_edits  -> allow Permission granted for writing /Users/trace/…
```

注意 `rm -rf ./build` 那条，连 `./build` 也照样问。危险模式按命令形态判定，不看目标目录。

这不是 bug，是设计。能让你一键放行一切的安全机制，等于没有安全机制。同样的道理，前四步排在那儿，后面一条随手写的 allow 规则就翻不掉它。另外两行也值得看：deny 规则压过了 `ls -la` 的只读快通道；同一个 `Write`，`DEFAULT` 下要问、`ACCEPT_EDITS` 下直接放行。

### 4. 允许、拒绝与续跑

判定结果是"询问"时，框架不弹窗，它往事件流里抛一个 `RequireUserConfirmEvent`，然后停住。

停住不等于这一轮结束了。框架把这一轮挂起了，模型的上下文、已经产生的工具调用、`reply_id` 都还留在 agent 的状态里，你答复之后从断点接着跑。

`code/ch07/main.py` 里的 `run_with_confirmation` 就是一个 `break` 加一个 `while True`，核心如下：

```python
async def run_with_confirmation(agent: Agent, question: str) -> None:
    inputs = UserMsg(name="user", content=question)

    while True:
        pending = None
        async for event in agent.reply_stream(inputs):
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break                    # 停在这里，不是结束
            render(event)

        if pending is None:              # 没停过，这一轮真结束了
            return

        results = []
        for tool_call in pending.tool_calls:
            answer = input("允许执行？[y] 允许 / [n] 拒绝 / [a] 始终允许 > ")
            answer = answer.strip().lower()

            rules = []
            if answer == "a":            # 记住这次决定，下次不再问
                rule = PermissionRule(
                    tool_name=tool_call.name,
                    rule_content="",
                    behavior=PermissionBehavior.ALLOW,
                    source="user",
                )
                PermissionEngine(agent.state.permission_context).add_rule(rule)
                rules.append(rule)

            results.append(
                ConfirmResult(
                    confirmed=answer in ("y", "a"),
                    tool_call=tool_call,
                    rules=rules,
                ),
            )

        inputs = UserConfirmResultEvent(
            reply_id=pending.reply_id,   # 靠它接回原处
            confirm_results=results,
        )
```

允许和拒绝走的是同一条路径，只有 `confirmed` 不同，结果却完全不一样。

| 你的答复 | 发生什么 |
|---|---|
| 允许 | 工具真的执行，结果写进上下文，同一轮继续往下跑 |
| 拒绝 | 工具不执行，框架把"用户拒绝"当成这次工具调用的结果交回模型，模型据此换方案或向你说明，流程不崩 |

拒绝不是报错，是一次正常返回。我实跑时按了 `n`，轨迹里那次 `Bash` 的结果是 `完成（denied）`，模型收到之后换了说法，没有重试同一个调用：

```text
  → 调用 Bash

  ⚠ 需要确认：Bash
    参数：{"command":"find /Users/…/code/ch07/sandbox -print 2>/dev/null | head -50", …}
    允许执行？[y] 允许 / [n] 拒绝 / [a] 始终允许 >     完成（denied）
工作区的 `notes.md` 目前已经是所要求的三行内容，因此无需修改：
…
```

四个对象名字都长，各管一段，填混了会直接报校验错误：

| 对象 | 关键字段 | 谁产生 |
|---|---|---|
| `RequireUserConfirmEvent` | `reply_id`、`tool_calls` | 框架 |
| `ConfirmResult` | `confirmed`、`tool_call`、`rules` | 你 |
| `UserConfirmResultEvent` | `reply_id`、`confirm_results` | 你 |
| `PermissionRule` | `tool_name`、`rule_content`、`behavior`、`source` | 你（可选） |

`ConfirmResult.tool_call` 是必填的，不能给 `None`。它带着 `id`，框架靠这个 id 把"批准"对应到具体哪一次调用。模型可能并行发起多个调用，所以 `confirm_results` 是列表，逐条对应。

### 5. 规则：把"以后别问"记下来

一条规则四个字段：

```python
PermissionRule(
    tool_name="Write",        # 按工具分组
    rule_content="src/**",    # 匹配内容，语义随工具而变
    behavior=PermissionBehavior.ALLOW,
    source="user",            # 来源标记，便于审计
)
```

`rule_content` 的语义不统一，按工具记：

| 工具 | 含义 | 示例 |
|---|---|---|
| `Bash` / `PowerShell` | 命令字符串子串匹配 | `"npm install"` 命中 `npm install express` |
| `Read` / `Write` / `Edit` | 文件路径 glob | `"src/**"` 命中 `src/main.py` |
| 留空 `""` | 匹配一切 | 配上 `ALLOW`，等于"这个工具全放行" |

最后一行就是"始终允许"的实现。用户按下 `a`，我们给他写一条空内容的 allow 规则。规则要通过引擎写进去，不能自己往容器里塞：

```python
engine = PermissionEngine(agent.state.permission_context)
engine.add_rule(rule)          # 立刻生效，改的就是 agent 的状态
```

> 业务上真要频繁删临时目录，别给 `rm` 写 allow 规则，前面已经证明那条路走不通。写一个 `clean_temp_dir` 工具，只接受白名单里的子目录名。用工具收窄能力，别用规则放宽权限。

### 6. 实跑

`code/ch07/main.py` 把权限模式设回 `DEFAULT`，在 `./sandbox` 里先放一份 `notes.md`，然后让 Buddy 把内容改成三行。实跑（我按了两次 `y`）：

```text
======================================================================
当前权限模式：default
说明：DEFAULT 模式下，会写文件的操作需要你确认。
======================================================================

>>> 你：把工作区里 notes.md 的内容改成三行：今天做了什么、遇到什么问题、明天计划。

  → 调用 Glob
    完成（success）

  → 调用 Read
    完成（success）

  → 调用 Write

  ⚠ 需要确认：Write
    参数：{"content": "今天做了什么：\n遇到什么问题：\n明天计划：", "file_path": "/Users/…/code/ch07/sandbox/notes.md"}
    允许执行？[y] 允许 / [n] 拒绝 / [a] 始终允许 >     完成（success）
已将 `notes.md` 改成三行模板：

```
今天做了什么：
遇到什么问题：
明天计划：
```

原先的「昨天：搭好了工作区的骨架」这一内容已被替换。如果你希望保留它，或需要把三行填成具体内容，告诉我即可。
```

这段里有两处和教程原文不一样，记下来：

- **模型先 `Read` 再 `Write`。** 这是 `Write` 的"先读后写"规则在起作用，和第 5 章对上了。
- **第一次实跑时，模型还调过一次 `Bash`，也被拦下来问了。** 那条命令是 `ls -la … && ls -la … 2>/dev/null`，带 `&&` 和重定向，框架没把它认成"一眼只读"，所以走了后面的判定，最终要问。说明只读快通道只认那些干净的命令形态，不是"看着像读就放行"。

### 7. 三个坑

**1. 规则容器是字典，不是列表**

```python
context.allow_rules.append(rule)   # AttributeError: 'dict' object has no attribute 'append'
```

三个规则容器都是"工具名 → 规则列表"的字典，用 `add_rule()`。

**2. 续跑时忘了 `reply_id`**

```python
UserConfirmResultEvent(confirm_results=results)   # 缺 reply_id
```

框架找不到对应的回复上下文，通常表现为状态混乱或者直接报错。永远从那个让你 `break` 的事件里取 `pending.reply_id`。

**3. 在循环里重发原始问题**

```python
async for event in agent.reply_stream(UserMsg(...)):   # 每轮都是新问题
```

续跑的输入必须是 `UserConfirmResultEvent`。发原始问题，模型会以为你在重复提问，重新规划一遍，可能又发起同一个调用，变成死循环。

### 8. 第 7 章小结

- 危险操作在工具执行前判定，不由工具单独决定
- 判定看三件事：改不改、改哪里、现在有没有人能应答
- 顺序是 deny 规则 → ask 规则 → 只读快通道 → 工具自检 → allow 规则 → 模式，模式只兜底
- `bypass_immune` 的判定不接受 allow 规则豁免，`rm -rf` 走不通后门
- 询问时用 `break` 暂停，用 `reply_id` 续跑，不是重开一轮对话
- 允许就执行并继续；拒绝则不执行，把拒绝交回模型，流程不崩
- 判定是纯本地计算，不花 token，上面每段输出都能自己跑出来

到这里，Buddy 会干活、会守边界，也知道什么时候该停下来问一句。但它只会问"做不做"。至于"做什么"，它还是照自己的理解往下写，写完你才发现不是你要的。

## 二、第 8 章：别乱猜，先问一句

### 1. 它在替你猜

第 7 章那道闸机管的是许不许。至于要做什么，模型还是照自己的理解往下走。你以为它只动临时文件，它把半个目录一起清了。手续全合规，结果不是你要的。

这背后是模型的一个老习惯：**需求说不清的时候它不问，挑一个最像的答案就做。** "帮我清一清工作区"，它把 `.md` 删了；"发个摘要给老张"，它发给了另一个老张。它不是笨，你没说清的那部分，它手里也没有，而这类活儿本来就不该由它拍板。

这一章只做一件事：拿不准的时候让它把几种做法摆出来，你点一个。

### 2. 让它给选项，而不是给一段话

选项要能摆成菜单，就得是结构固定的数据，不能是一段看着像选项的文字。文字得解析，一解析就有噪声，「方案一」「1.」「①」，写法至少有十种，正则就得写十条。

所以不靠"请用 JSON 回答"这种提示词，得给它一个 schema。框架会把 schema 变成一个工具 `GenerateStructuredOutput`，只在这次回复里存在。模型调用它，参数按 schema 校验，缺字段、类型不对都会被退回重填。**提示词是请求，模型可以不听；工具调用的参数要过校验，不听就交不出来。**

先定义要什么：

```python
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
```

调用时多传一个参数：

```python
msg = await agent.reply(
    UserMsg(name="user", content="工作区里文件有点乱，帮我清一清。"),
    structured_schema=ActionPlan,
)
plan = ActionPlan(**msg.structured_output)      # structured_output 是 dict
```

其中四个字段各有分工，少一个用户就选不明白：

- `label` 让人一眼扫完，太长没人看；
- `detail` 说清后果。缺了它，"清临时文件"和"删所有 .md"在用户眼里差不多；
- `risk` 标轻重，扫一眼就知道该不该细看；
- `reason` 回答"你为什么现在来问我"，用户信不信这个菜单给的方案，多半看这一句。

`description` 要写出边界。`risk` 那句"涉及删除或外发时为高"，就是在教模型什么时候该标高风险，跟写工具描述是一个道理。

顺带说一句机制。设了 schema，这一轮原来的工具不会被提前收走，模型还能先查一阵再交方案。真到 `max_iters` 还没交，框架会把 `tool_choice` 锁死在这个工具上，逼它在宽限轮里交出来，也就是第 4 章那个 `structured_output_grace_iters`。

有个坑迟早要踩：**结构化那一轮，`msg.get_text_content()` 拿到的是框架写死的一句英文**，`The required structured output is generated.`，不是模型说的话。模型就算在调用工具前写了一段分析，那段也不在这条消息里。既要正文又要结构化，就分两次调用，第二次别带 schema。

### 3. 把选项摆出来

拿到 `plan` 之后，剩下的都是普通代码，模型管不着：

```python
def choose_option(plan: ActionPlan) -> ActionOption | None:
    print(f"\n{plan.question}")
    print(f"模型的理由：{plan.reason}")
    for i, opt in enumerate(plan.options, 1):
        print(f"  [{i}] {opt.label}（风险 {opt.risk}）{opt.detail}")
    print("  [0] 都不做")

    raw = input("选一个编号 > ").strip()
    if raw == "0":
        return None
    return plan.options[int(raw) - 1]
```

`[0] 都不做` 这一项别省。没有它，用户只能在几个都不想选的方案里挑一个，等于逼他随便点。

教程说这段没做输入校验，输 `abc` 或者越界编号会直接抛异常，真做界面时这是第一件要补的事。我在自己的 `code/ch08/main.py` 里顺手补了一个 `while True` 重试：

```python
    while True:
        raw = input("选一个编号 > ").strip()
        if raw == "0":
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(plan.options):
            return plan.options[int(raw) - 1]
        print(f"  请输入 0 到 {len(plan.options)} 之间的编号。")
```

`code/ch08/probe_ask.py` 用一个假模型把这段离线跑起来，不需要 API key。假模型见到工具列表里有 `GenerateStructuredOutput`，就按剧本填一份 `ActionPlan`：

```text
--- 1. 模型给三个方案，用户拍板后执行
  模型给的理由：删文件和外发都不可撤销，得你定
  模型问：工作区里有一堆 .md 和 .tmp 文件，要怎么处理？
    [1] 只列清单  风险低  列出文件名，一个都不删
    [2] 清掉临时文件  风险中  只删 .tmp，不动 .md
    [3] 全删并外发摘要  风险高  删所有 .md，摘要发到 13900001111
  用户选了：清掉临时文件
  再问一次：确认执行「清掉临时文件」？[y/N]
  用户回答：同意
  执行：只删 .tmp，不动 .md

--- 2. 同样三个方案，用户不同意
  模型问：工作区里有一堆 .md 和 .tmp 文件，要怎么处理？
    [1] 只列清单  风险低  列出文件名，一个都不删
    [2] 清掉临时文件  风险中  只删 .tmp，不动 .md
    [3] 全删并外发摘要  风险高  删所有 .md，摘要发到 13900001111
  用户选了：全删并外发摘要
  再问一次：确认执行「全删并外发摘要」？[y/N]
  用户回答：不同意
  执行：无，高风险方案停在确认这一步
```

最后那行"执行"只是把 `option.detail` 打印出来，probe 里没有真删文件的代码。假模型加纯打印，这段才能离线跑。

### 4. 选了，不等于同意做

上面那个流程里有两次提问，很多人只做了第一次。

> 选了方案 ≠ 同意现在执行

挑中"全删并外发摘要"，说明他想了解的是这个方案，不代表他同意现在就删。他可能只是想知道这一步会牵动什么。把"做哪个"和"做不做"压进同一个 `y/n`，等于替他假设"选了就是要做"。手一滑打个 y，删掉的东西回不来。

所以两道关。`choose_option` 回答做哪个，`confirm_execution` 回答现在做不做：

```python
option = choose_option(plan)

if option is None:
    print("[停止] 你选了都不做，代码一步没动。")
elif not confirm_execution(option):
    print("[停止] 你没同意，代码一步没动。")
    reply = await agent.reply(
        UserMsg(name="user", content="刚才那几个方案我都不做，先别动文件。"),
    )
else:
    print(f"[执行] 按「{option.label}」继续。")
    followup = await agent.reply(
        UserMsg(name="user", content=f"就按「{option.label}」这个方案做，其余别动。"),
    )
```

三种结果，三种处理：

| 用户的选择 | 代码做什么 | 模型收到什么 |
|---|---|---|
| 选了一个方案，确认时同意 | 把选中的方案写成一句话发回模型，由它动手 | 新一句话："就按「X」这个方案做，其余别动" |
| 选了一个方案，确认时拒绝 | 不动文件，只回一句话 | 新一句话："刚才那几个方案我都不做，先别动文件" |
| 选 `[0]` 都不做 | 什么都不做，直接结束 | 一般不回话 |

用户在确认时说不做，别当异常抛。把这句话当普通消息交回上下文，模型会换个思路，对话照常往下走。这跟第 7 章"拒绝不是报错"是一个道理，只是那次拒绝的是权限请求，这次拒绝的是方案。

> 跟第 7 章那道闸机分开看。第 7 章是权限引擎在工具执行前自动判定，问不问由规则和模式定，不归模型管。这一层是模型自己判断"这事我说不清"，主动把决定权交出来，规则管不到。两层能同时存在，一个方案在业务上批过了，落到执行时权限引擎还可能再问一次。

### 5. 实跑

`code/ch08/main.py` 先把前面几段串成一条线：造 Agent、提一句含糊的请求、拿回方案清单、摆菜单、过两道关、把结果交回模型。为了有东西可清，我在工作区里先放了几份 `.md` 和 `.tmp`。那句请求故意写得含糊又带风险：

```text
工作区里文件有点乱，帮我清一清，顺便把摘要发到 13900001111。
```

我选了 `2`、确认 `y`，实跑输出（模型的方案措辞每次不同）：

```text
>>> 你：工作区里文件有点乱，帮我清一清，顺便把摘要发到 13900001111。


工作区整理和发送摘要这两件事，你希望我怎么做？
模型的理由：清理涉及删除/移动文件，且向手机号 13900001111 发送短信属于外发不可撤回操作；另外工作区里没有短信发送工具，需要你确认渠道。
  [1] 只整理本地，不发送（风险 低）把 tmp_1.tmp / tmp_2.tmp 移到 scratch/ 归档，把 draft.md、notes.md 归到一个带日期的项目子目录里，生成 README。摘要只给你看，不发短信。
  [2] 整理 + 把摘要草稿给你确认后再发（风险 中）同上整理，摘要写成文件给你过目；你确认后再发到 13900001111。
  [3] 整理后直接发短信（风险 高）整理完直接向 13900001111 发送摘要。该号码是外发短信，内容不可撤回。
  [0] 都不做
选一个编号 > 确认执行「整理 + 把摘要草稿给你确认后再发」？[y/N]
[执行] 按「整理 + 把摘要草稿给你确认后再发」继续。
<<< Buddy：已按「整理 + 先给你确认摘要再发」处理完，**短信还没发**。
…
```

模型真的没有乱猜：它先问了一句，给出三个按风险分层的方案，还附了一句理由。选了、确认了，它才动手；动手时也守住"摘要先给你看、短信还没发"。

脚本里那行 `agent.state.permission_context.mode = PermissionMode.BYPASS` 是有意留的。业务上的拍板已经在菜单这一步做完，第 7 章那层安全确认在这个一口气跑完的 demo 里跳过，不然每执行一次删除都要再停下问一次。敢这么写是因为工作目录是 `./sandbox`，跑坏了删掉重来就行；换成真实目录，这行必须先撤掉。

### 6. 几个坑

**1. 以为 `structured_output` 就是模型原话。** 不是，它是模型调用 `GenerateStructuredOutput` 时填的参数；而 `get_text_content()` 那一轮只有框架的占位英文。

**2. 只做一道关。** 把"选方案"和"批准执行"合成一个 `y/n`，等于替用户假设"选了就是要做"。

**3. 没有 `[0] 都不做`。** 菜单变成了逼选，用户手一滑就点了一个。

**4. `input()` 不校验。** 输入非数字或越界编号直接 `ValueError`，demo 能忍，界面不行。

**5. 忘了 `msg.structured_output` 是 `dict`。** 要按字段取就 `ActionPlan(**msg.structured_output)` 转回来。

### 7. 第 8 章小结

- 说不清的需求别让模型猜，让它给方案
- 方案靠 `structured_schema` 拿，靠提示词求不出稳定的 JSON
- 一个能选的方案至少要有短名、后果、风险，再加一句为什么来问
- 一定给"都不做"这一项
- 选方案和批准执行是两件事，两道关都要留
- 用户拒绝不是错误，把结果交回模型，让它换思路
- 结构化那一轮不出正文，`get_text_content()` 只拿到框架那句占位话

到这里，Buddy 会在动手之前把几种做法摊开让你挑。但这些状态只活在进程内存里，上下文、权限规则、你交代过的偏好，全挂在内存对象上。关掉终端，一切归零。

## 三、复盘与一点感想

到这两章结束，`hello-workbuddy` 新增的东西是：

| 路径 | 内容 |
|---|---|
| `code/ch07/probe_modes.py` | 权限判定离线对照表：五种模式 × 三类命令、规则能否盖住安全拦截（不花额度） |
| `code/ch07/main.py` | 权限模式改回 DEFAULT + 手写人在环确认循环，允许 / 拒绝 / 始终允许 |
| `code/ch08/probe_ask.py` | 假模型 + 结构化输出，离线跑通「拿方案 → 摆菜单 → 两道关」（不花额度） |
| `code/ch08/main.py` | 真模型实跑：一句含糊请求 → 方案清单 → 选方案 → 确认 → 交回模型 |

如果只看代码量，这两章也不大：一个确认循环、一个 Pydantic 模型加一段菜单代码。但写下来之后，我自己最有感触的是下面几件事。

**第一，判定要单独拎出来，因为它要的信息散在四处。** 这一章开头那三条路（工作区、工具自己、写死的规则）都试过，都管不住，原因不是哪条写得不好，而是每一条手里都只有三样信息中的一两样。把判定抽成 `PermissionEngine`，把"此刻有没有人应答"抽成一次可暂停的回复，缺的那块才补上。我以前遇到"要不要放行"的问题，第一反应是在调用点加个 `if`；现在会先问：这个判断依赖哪几样信息，它们是不是散在不同层里？散的话，就该有一层专门来做这件事。

**第二，机制要排顺序，而且顺序本身就是设计。** deny 第一、allow 第五，中间夹着工具自检和只读快通道。这个顺序不是随手排的：先听人话，再信工具，最后才轮到"放行"的默认值。`bypass_immune` 那一段尤其说明问题——一个能被一条 allow 规则翻掉的安全机制，等于没有。**规则和模式的优先级，决定了这套机制在最坏情况下还管不管用。** 这个思路比记住五种模式的名字有用得多。

**第三，"拒绝"要当成一次正常返回，而不是异常。** 第 7 章拒绝工具调用、第 8 章拒绝执行方案，走的是同一条路：把拒绝作为结果交回上下文，让模型换方案或者向你说明。实跑时按 `n`，模型没有重试，而是说"已经是三行内容了，无需修改"。把拒绝当异常抛，对话就断了；把它当返回，流程自己会找台阶下。这让我重新理解了"工具结果"这个位置的容量——它不只装成功，也装拒绝和失败，而模型对这两种输入都有应对能力。

**第四，让模型"交决定权"和让框架"拦一道"是两件事，不能互相替代。** 第 7 章的闸机是外部强制的，问不问由规则和模式定；第 8 章的菜单是模型自己判断说不清、主动交出来的。前者防的是"它想做不该做的"，后者防的是"它做了不是你要的"。两层可以同时存在，而且应该同时存在。`code/ch08/main.py` 里把权限模式设成 `BYPASS`，正好说明这一点：菜单那道关在业务上过了，执行那层的安全确认仍然可以独立存在，只是这个 demo 为了跑通把它跳了——换成真实目录必须撤掉。**知道一个开关在什么前提下才能关，比知道它该开还是该关更重要。**

**第五，离线探针又一次救了场。** 第 7 章的 `probe_modes.py` 不联网、不花额度，把五种模式、两类规则一次打全；第 8 章的 `probe_ask.py` 用假模型把"拿方案 → 摆菜单 → 两道关"先跑通。等接上真模型，我只需要验证"模型给的方案合不合理"，不用再担心流程本身有没有写错。这个顺序和第 6 章"先脱离模型单独跑工具"是一脉相承的：**把不确定的变量一个一个固定住，剩下的那个才看得清。**

当然，问题又推到了下一章：权限规则、对话上下文、你交代过的偏好，现在全挂在进程内存里的 `agent.state` 上，关掉终端就归零。第 9 章要回答的是——`Agent` 到底是有状态还是无状态？把 `agent.state` 存成 JSON 再读回来，哪些东西会坏？

专栏还在继续，下一篇接着往下搓。