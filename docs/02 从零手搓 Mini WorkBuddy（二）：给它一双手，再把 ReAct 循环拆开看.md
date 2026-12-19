---
title: 从零手搓 Mini WorkBuddy（二）：给它一双手，再把 ReAct 循环拆开看
description: 接着上一篇的进度做第 3、4 章：把普通函数变成模型看得懂的 JSON Schema，让 Buddy 第一次真的读时间、数数、写文件、跑命令；再把手写的 ReAct 循环和框架版并排跑一遍，把每一拍摊成事件时间线，并实测并发与迭代上限。
tags:
  - Agent
  - AgentScope
  - Mini-Work-Buddy
  - Python
  - 口播稿
categories:
  - Agent
abbrlink: 25c7363c
date: 2026-12-19 23:40:00
updated: 2026-12-19 23:40:00
---

上一篇结束时，Buddy 已经能把自己的消息结构和事件流看得很清楚了，但它依然只是个"嘴"——问它"现在几点"，它会笃定地报一个格式挑不出错的时间，而这个时间没有任何意义。

第 3 章要给它一双手，第 4 章则要把它背后那个转圈的循环扒开看。这两章加起来，才算见识了 Agent 的一半机芯。

代码已经同步推进到 `code/ch03/` 和 `code/ch04/`，下面还是照旧，用大白话把学了什么、实际跑出来什么样、哪里容易写错，捋一遍。

<!-- more -->

## 一、第 3 章：模型不伸手，它只递一张申请单

### 1. 一次工具调用里，谁做什么

动手之前必须先把分工想明白，不然会一直误以为"模型自己去查了时间"。

模型只做一件事：接着你的话往下写文本。它被关在一间没有窗户的小黑屋里，看不见你的文件，也没有时钟。所谓"调用工具"，从头到尾是这样发生的：

| 步骤 | 谁做的 | 发生了什么 |
|---|---|---|
| 1 | Agent | 把系统提示、历史消息，和一份工具清单（JSON Schema）一起发给模型 |
| 2 | 模型 | 只吐出一个结构化的 `tool_call`，写明工具名和参数 JSON |
| 3 | 框架 | 找到对应工具，校验参数，真正执行 |
| 4 | Agent | 把结果包装成结果消息写回上下文 |
| 5 | Agent | 带着新上下文再问一次模型；模型若还想调工具，回到第 2 步 |

第 2 步和第 3 步之间的那条线，值得停一下：**模型说"要做什么"的时候，世界毫无变化；框架真的去做了，文件才被打开，命令才跑起来。**

就这么一条分界线，后面三种现象立刻都说得通了：

- 工具描述写得不好，模型在第 2 步就可能选错工具，或者干脆不调；
- 工具执行报错不会让程序崩，错误在第 4 步作为结果回传，让它自己想办法；
- 权限拦截可以卡在第 2、3 步之间——申请已经递出来了，但活还没干。

### 2. 函数怎么变成说明书

模型不认识你的 Python 函数，它只认 JSON Schema。好消息是这活儿不用手写：AgentScope 的 `FunctionTool` 把一个普通函数塞进去，就能翻译出模型看得懂的那份说明书。

`code/ch03/schema_demo.py` 不用 API Key，直接把翻译结果打出来，等着看自己写的那点东西去了哪。跑完对照出这张表：

| 你写的 | 变成了 | 模型拿它干嘛 |
|---|---|---|
| 函数名 `count_text` | `name` | 调用时点名 |
| docstring 的摘要段 | `description` | 判断什么时候该用这个工具 |
| 类型注解 `text: str` | `parameters.properties.text.type` | 构造合法参数 |
| `Args:` 下的说明 | 参数的 `description` | 知道每个参数填什么 |

不过实跑一遍才发现，有几个细节光看表看不出来。

**第一，docstring 有没有 `Args:` 段，展开方式不一样。** 有 `Args:` 的时候，`description` 只留摘要那一行，`Args:` 以下拆给各个参数；没有 `Args:` 的时候，整段 docstring 都塞进 `description`。所以我给 `get_current_time` 写的那三行"遇到时间问题必须调用本工具"，是真整段进了 `description` 的：

```json
"description": "获取当前的日期和时间。\n当用户询问\"现在几点\"\"今天几号\"\"星期几\"这类问题时使用本工具。\n你无法感知真实时间，遇到时间问题必须调用本工具，不要凭记忆回答。"
```

**第二，带默认值的参数不会进 `required`。** `pad_text(text: str, width: int = 10)` 翻译出来，`required` 里只有 `text`，而 `width` 多了个 `"default": 10`。模型靠这个就知道这个参数可以不填。

**第三，反例长得非常直观。** 少了类型注解：

```python
def bad_no_annotation(text):
    """统计文本字数。"""
```

翻译出来的 `properties.text` 是一个空对象 `{}`——`required` 里照样列着 `text`，可惜没有类型也没有说明，模型知道有个参数却不知道填字符串还是数字。反过来，类型注解齐了但 docstring 只写四个字"统计文本。"，`description` 一字不多，模型也就无法判断什么时候该伸手。

所以写工具描述的标准，不是"这个函数做了什么"，而是"**什么情况下应该用它**"。后者的典型写法长这样：

> 执行精确的算术运算。当需要计算、核对数字时必须使用本工具，不要心算。

多出来的那半句是触发条件。这一点在第 1 章看着像废话，等工具一多、边界一模糊，它就是能不能被正确选中的分水岭。

### 3. Toolkit：工具需要一个登记处

有了函数，还要把它们登记到同一个地方。这个登记处就是 `Toolkit`，它在本章干三件事：**注册**（记住有哪些工具）、**翻译**（把每个工具转成 JSON Schema 附在每次请求上）、**调度**（模型说调 `Read`，它负责找到那个实例并执行）。

`code/ch03/list_tools.py` 把注册了五个工具之后的清单打了出来——这就是模型每次推理前看到的世界：

```text
==================================================================
模型能看到的工具清单（共 5 个）
==================================================================
· get_current_time
  描述：获取当前的日期和时间。
  参数：无
· count_text
  描述：统计一段文本的字符数、中文字数与行数。
  参数：['text']
· Read
  描述：Reads a file from the local filesystem. You can access any file directly by using this tool.
  参数：['file_path', 'offset', 'limit', 'pages']
· Write
  描述：Writes a file to the local filesystem.
  参数：['file_path', 'content']
· Bash
  描述：Executes a bash command and returns its output.
  参数：['command', 'description', 'timeout']
```

两个内置工具的描述里藏着一个后面几章才会细讲的信息：`Read` 标着只读，但它的原话是 `You can access any file directly`，**只读不等于不越界**——它没有"工作区"这个概念，参数要的是绝对路径，工作区外面的文件它照读不误。这口锅第 5 章和第 7 章再背。

### 4. 装进 Agent，问它三个问题

零件齐了。`code/ch03/main.py` 把它们拼成一个完整的 Agent，和前两章相比只多了工具这一层：

| 部分 | 作用 |
|---|---|
| `build_model()` | 连上模型（第 1 章） |
| `get_current_time()` / `count_text()` | 两个自定义工具（放在 `tools.py`） |
| `build_toolkit()` | 把 5 个工具装进注册表 |
| `main()` | 建 Agent，依次问三个问题 |

问题写死在代码里、不做成 `input()`，是故意的：每次跑出来都一样，也不会有人随手输一句"帮我清理下磁盘"，让 AI 真去删文件。

实跑出来的三段答复是：

```text
[你] 现在几点？今天星期几？
[Buddy] 现在本地时间是 23:24:44（UTC 15:24:43，即 UTC+8 时区），今天是星期六（2026年12月19日）。

[你] 帮我数一下这句话有多少字：今天天气不错，适合写代码。
[Buddy] 今天天气不错，适合写代码。
- 总字符数：13
- 中文字：11（"今天天气不错适合写代码"）
- 其余 2 个是标点：，和 。
- 行数：1

[你] 把 1 到 20 的 FizzBuzz 写成 fizz.py，然后用 python fizz.py 跑一遍，把标准输出原样贴给我。
[Buddy] fizz.py 已写好并运行，标准输出如下：
1
2
Fizz
4
Buzz
...
```

前两问只是"查一下"，答完就结束。时间和字数都不是模型算的，是工具返回值回传后它照着念的——到这一章，Buddy 才第一次真正"知道"外部世界的事。

第三问才是重头戏：它在你电脑上生成了脚本，还真把解释器调起来跑了一遍。这一问里那个循环转了三轮——第一轮 `Write` 把 `fizz.py` 写到磁盘，第二轮 `Bash` 执行 `python fizz.py`，第三轮模型看到命令输出，才组织出最后那段答复。**那 20 行数字不是模型"写"出来的，是框架回传的。**

我顺手把第三问之后的一次调用换成了 `reply_stream()`，只看事件：

```text
[你] 现在几点？
  MODEL_CALL_START
  TOOL_CALL_START      name='get_current_time'
  TOOL_RESULT_END      state='success'
  MODEL_CALL_START
  REPLY_END            finished_reason='completed'
[Buddy] 现在是 23:24:54，星期六。
```

这就是 3.1 那张往返表在真实事件流里的样子：模型发起 → 框架执行 → 再问一次 → 收工。第 2 章学的事件名字，到这里全对上了号。

### 5. 这段代码能跑通，靠三个不显眼的写法

**一、`system_prompt` 里那句"必须调用工具"。** 模型有很强的"直接回答"惯性，尤其面对简单问题。明确要求它信息不足时调工具，能明显减少凭记忆硬答。这是最实用的一条提示词技巧：**给模型一条撤退路线，它才不会硬编一个答案。**

**二、`PermissionMode.BYPASS`。** 给了 `Bash`，它就能真的动你的电脑。命令行脚本没有确认界面，`Bash` 默认会"停下来等人点头"，不处理就会卡死。所以这里先整体放行，把注意力放在"工具能不能用起来"，第 7 章专门讲怎么管住它。那时你会把这行删掉。

**三、用 `PATH` 把 `python` 钉在当前解释器上。** 模型在第 2 步发起的调用，参数就是一条 `python fizz.py`——它不知道你的 Python 装在哪，只是照着"人类一般这么敲"写了一条命令。真正把 `python` 变成某个具体可执行文件的，是执行命令的那个 shell：它会去 `PATH` 里挨个目录找第一个叫 `python` 的。所以代码里有这么一行：

```python
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")
```

`sys.executable` 是正在跑 `main.py` 的那个解释器，把它所在目录插到 `PATH` 最前面，shell 找 `python` 时第一个就撞上它。那让模型在命令里直接写绝对路径行不行？路径含空格就得加引号，而引号经 shell 转发后常被当成命令名的一部分；不加引号，空格又把命令拆成两段。命令里只留 `python` 一个词，这些坑全绕开了。

### 6. 三个常见错误

- **函数没写类型注解**：schema 里参数塌成 `{}`，模型知道有这个名字却不知道填什么类型。
- **docstring 只写函数名**："统计文本"这四个字，模型判断不了什么时候该用，于是该用的时候不用，不该用的时候乱用。
- **工具返回了非字符串**：框架只做一层兜底，`None` 变成 `null`、自定义对象变成带内存地址的字符串。模型看见 `null`，读不出"这次失败了"，多半当成"没有数据"接着往下编。统一返回字符串，措辞由你控制。

跑起来之后，模型写错代码会怎样也很值得看一眼：假设它生成的 `fizz.py` 少了个冒号，`Write` 照写不误（它只负责写，不检查语法），`Bash` 执行时抛 `SyntaxError`，这段 stderr 会作为工具结果回传，模型在下一轮"看得见"自己错在哪，于是补上冒号重来。**写代码 → 跑起来 → 看报错 → 改代码，错误不是终点，而是下一轮的输入。**

## 二、第 4 章：把 ReAct 循环拆开看

第 3 章那张往返表的最后一行写着"模型若还要调工具，就回到第 2 步"。这句话一笔带过，答案留给了第 4 章：**一次任务到底转几轮？什么时候停？停不下来怎么办？**

### 1. 先手写一遍：60 行，不 import agentscope

`code/ch04/bare_loop.py` 直接调 OpenAI SDK，把循环的骨架摊在明面上：问模型 → 它要工具 → 我替它执行 → 结果回填 → 再问一遍。

```python
for i in range(1, max_iters + 1):
    resp = await client.chat.completions.create(model=MODEL_NAME, messages=messages, tools=TOOLS)
    choice = resp.choices[0].message
    print(f"  [第 {i} 轮] tool_calls={len(choice.tool_calls or [])} finish_reason={finish}")

    # 没要工具，说明它准备直接回答 —— 循环在这里停
    if not choice.tool_calls:
        return choice.content or ""

    # 要了工具：把这次 assistant 消息原样存回历史
    messages.append({
        "role": "assistant",
        "content": choice.content,
        "tool_calls": [tc.model_dump() for tc in choice.tool_calls],
    })

    # 逐个执行，结果作为 tool 消息追加，编号用 tc.id 配对
    for tc in choice.tool_calls:
        try:
            if name not in REGISTRY:
                raise LookupError(...)
            args = json.loads(tc.function.arguments or "{}")
            result = REGISTRY[name](**args)
        except Exception as exc:
            result = f"工具执行失败：{exc}"
        messages.append({"role": "tool", "tool_call_id": tc.id, "content": str(result)})
```

实跑输出短得有点好笑：

```text
[你] 现在几点？顺便数一下这句话有多少字：手写循环其实不复杂。
  [第 1 轮] tool_calls=2 finish_reason=tool_calls
           → 调用 get_current_time({})
           → 调用 count_text({'text': '手写循环其实不复杂。'})
  [第 2 轮] tool_calls=0 finish_reason=stop
[Buddy] 现在是 2026年12月19日 23:26:49，星期六。「手写循环其实不复杂。」共 10 个字符，其中中文 9 个字。
```

两轮。第一轮模型一次要了两个工具，两次调用在**同一轮**里；第二轮它不再要工具，`if not choice.tool_calls` 命中，收工。所以"转几轮"的答案是：**圈数不固定，正常结束时等于出现工具调用的轮数加一，最后一圈是来交答案的。**

看这段输出要盯骨架，别盯模型措辞。骨架就是 `tool_calls=2 → tool_calls=0`。而真正容易写错的不是"转圈"，是圈里的四件事。

#### ① 循环凭什么停

很多人以为循环会转到"任务做完"为止。大体没错，但做没做完只有模型自己知道。你手上能看见的信号只有一个：**这次响应里有没有 `tool_calls`**。没有，说明它认为信息够了；有，说明它还想要更多。

这条判断成立的前提是模型愿意主动要工具，而它愿不愿意，多半取决于第 3 章说的工具描述写不写得清楚。

还有个藏得深的坑：模型输出有长度上限，撞上时 `finish_reason` 变成 `length` 而不是 `stop`。掐在正文中间，一个 `tool_calls` 都没有，循环会按"正常结束"处理，交出去的是一句半截话；掐在工具参数里，`json.loads` 拿到半截字符串直接抛异常——**这正是参数解析也要包进 `try` 的原因**。所以 `finish_reason` 也得看一眼，`stop` 和 `tool_calls` 可以往下走，`length` 和 `content_filter` 要按异常处理。我在手写版里每一轮都把它打出来了。

#### ② `tool_calls` 必须原样存回历史

先明确一件事："历史"就是 `messages` 这个列表，每次调模型都把它整个发过去。模型之所以"记得"前几轮，不是它自带记忆，而是你每次都把这份记录重新递了一遍。

模型这一轮的回复不只是文字，还可能附带工具调用。这些调用必须和文字一起作为一条 `assistant` 消息存进 `messages`。漏了会怎样？API 校验时直接 400，大意是"`role=tool` 的消息必须是对一条带 `tool_calls` 的 `assistant` 消息的回应"。

我在 `bare_loop.py` 里加了个 `dump_history()`，把循环留下的骨架打出来，一眼就能看清配对关系：

```text
role=system     content='你叫 Buddy，需要用工具获取信息时必须调用工具。'
role=user       content='现在几点？顺便数一下这句话有多少字：手写循环其实不复杂。'
role=assistant  content=''  tool_calls_ids=['call_1ead69b0...', 'call_00700c03...']
role=tool       tool_call_id=call_1ead69b0...  content='2026-12-19 23:26:49，星期六'
role=tool       tool_call_id=call_00700c03...  content='总字符数 10，其中中文 9 个字。'
```

#### ③ 工具结果要按编号回填

`assistant` 里那两个 `id`，和 `tool` 里的 `tool_call_id` 是同一个值——这就是"配对"的全部含义。API 靠编号把结果认领回具体的调用，不看它排在第几个。规则很简单：**有一次调用就回一条结果**；模型一次要调三个，就回三条，各带各的 `tool_call_id`，少一条 API 就报错。顺序建议照调用次序排，按编号匹配不会吃亏，打乱了在别的实现上可能出事，没必要冒险。

#### ④ 异常必须变成结果

`try` 同时管着"解析参数"和"执行工具"两件事——这很关键。常见写法是只包后一件，看着也能跑，直到某天模型给的参数少了个引号，`json.loads` 在 `try` 外面当场炸掉，程序直接退出，前面十几轮一起没了。第二个坑更隐蔽：模型说要调一个 `REGISTRY` 里没有的工具名，直接 `KeyError` 一样能把程序带崩，所以要先查表，并且**把可用工具列表一起回给模型**——它正是靠这句话才知道该改成什么。

一句话总结这四件事：**异常不是要处理掉的麻烦，而是下一轮的输入。**

### 2. 换成 Agent：循环没消失，它换了个地方

同样的任务、同样的工具（`ch04/main.py` 直接从 `bare_loop.py` import 那两个函数，两边跑的是同一份实现），这次交给框架：

```python
agent = Agent(name="Buddy", system_prompt="...", model=build_model(),
              toolkit=build_toolkit(), react_config=ReActConfig(max_iters=10))
agent.state.permission_context.mode = PermissionMode.BYPASS

async for event in agent.reply_stream(UserMsg(name="user", content=question)):
    ...
```

一对比，最先注意到的是 `for i in range(...)` 那行没了——数圈数、往 `messages` 里追加、判断要不要再问一次，原来几十行干的事，现在一行不剩，全被 `Agent` 收进去了。

但循环没躲起来，只是换了个地方，就在你写的那行 `async for` 里。手写版的 `for` 用来数圈数；这里的 `for` 改成收事件：`MODEL_CALL_START` 表示又去问模型了，`TOOL_CALL_START` 表示模型点名要某个工具，`REPLY_END` 表示这次回复说完了。

我给 `code/ch04/main.py` 写了个时间线打印器，三样东西各管一件事：

- `DEPTH` 管缩进：`REPLY_START` 记 0，`MODEL_CALL_START` 记 1，`TOOL_CALL_START` 记 2，表里没登记的事件默认按 1 层处理；
- `IGNORE_EVENTS` 管过滤：`TOOL_CALL_END`、`TEXT_BLOCK_START` 这类没有载荷的过渡事件留在时间线上就是噪音，逐字增量 `*_DELTA` 也在这一行被跳过，不然光打字就刷满一屏；
- `payload(event)` 管挑字段：工具调用只取工具名，模型调用只取 `in= / out=`，一次回复结束只取结束原因。

实跑出来是这样：

```text
[你] 现在几点？顺便数一下这句话有多少字：手写循环其实不复杂。
----------------------------------------------------------------------
       0ms  REPLY_START
       1ms    MODEL_CALL_START
     821ms      TOOL_CALL_START        get_current_time
     912ms      TOOL_CALL_START        count_text
            （思考 62 字，不展开）
    1066ms    MODEL_CALL_END         in=2144 out=70
    1088ms      TOOL_RESULT_END        success
    1088ms      TOOL_RESULT_END        success
    1090ms    MODEL_CALL_START
            （正文）现在是 2026-12-19 15:26 UTC（即北京时间 23:26，星期六）。
            “手写循环其实不复杂。”——共 10 个字符，其中中文 9 个字。
    2400ms    MODEL_CALL_END         in=2246 out=202
    2400ms  REPLY_END              completed
----------------------------------------------------------------------
模型调用 2 次｜工具调用 2 次｜token in=4390 out=272｜总耗时 2400ms
```

和手写版对一下：骨架一模一样，都是问两次模型、调两次工具。差别在手写版只打两行 `[第 N 轮]`，这里换成了事件流。**耗时和 token 别照数字背，盯结构就行。**

有两个地方第一次看会卡住：

**一是 `MODEL_CALL_END` 居然排在 `TOOL_RESULT_END` 前面。** 原因是模型一边生成一边就把"要调哪两个工具"说出来了，`TOOL_CALL_START` 在流里陆续发出，直到这段生成写完才发 `MODEL_CALL_END`；工具要等参数齐了才开始跑，结果自然落在后面。

**二是 `TOOL_RESULT_END` 缩了两级，可它发生在 `MODEL_CALL_END` 之后。** `DEPTH` 记的是"这条事件属于哪一轮决策"，不是"它在时间上嵌在谁里面"。**按左边的毫秒看时间，按缩进看归属。**

这张时间线最直接的信息是时间花在哪：两次模型调用加起来 2.4 秒，工具执行总共几毫秒。慢的是等模型写字，不是干活。上下文越长，这趟回得越慢，token 也越贵。

### 3. 加餐实测：并发，和撞上 `max_iters`

**并发。** 第 3 章那张工具表里有一列"是否并发安全"，光看时间线是看不出来的——`get_current_time` 和 `count_text` 都太快了，串行跑撑死差一两毫秒，早被网络抖动盖过去。所以我写了个 `concurrency_demo.py`：两个工具各 `await asyncio.sleep(0.5)`，同样的问题跑两遍，只改一个开关 `is_concurrency_safe`：

```text
=== 并发（is_concurrency_safe=True）===
  TOOL_CALL_START  slow_a
  TOOL_CALL_START  slow_b
  TOOL_RESULT_END  state=success   (1706ms)
  TOOL_RESULT_END  state=success   (1706ms)
  → 两条结果相隔 0ms

=== 串行（is_concurrency_safe=False）===
  TOOL_CALL_START  slow_a
  TOOL_CALL_START  slow_b
  TOOL_RESULT_END  state=success   (1519ms)
  TOOL_RESULT_END  state=success   (2022ms)
  → 两条结果相隔 503ms
```

同一个开关，结果相隔 0ms 和 503ms。**改一点、看输出怎么变，比记住别人给的结论管用。**

**撞上 `max_iters`。** 我又把 `ReActConfig(max_iters=1)` 调小跑了一把，看框架撞限之后干什么。它没有立刻停：先塞一条提示、把工具全关掉，逼模型把已查到的内容整理成文字交出来——这次强制收尾也算一轮，跑完之后 `finished_reason` 记成 `exceed_max_iters`，并补发一个 `EXCEED_MAX_ITERS` 事件。

这里顺带学到一个框架细节：默认情况下 Agent 会往上下文里注入运行时状态（当前时间、上下文长度等），配置在 `InjectionConfig(inject_runtime_state=True)`。正因为有这条时间提示，问"现在几点"时模型有时会显得"本来就知道"——所以我把它也打出来，确认了这次该调的工具还是调了。

### 4. 手写版漏掉的七件事

那 60 行能跑通，甚至跑得不错，但只是演示级的循环。真干活问题就冒出来：**并发执行**（一个 `for` 串到底，模型点三个文件就多等两份时间）、**错误回灌**（超时、几十兆的返回值、超长报错一概不管）、**迭代上限**（撞上限只丢回一句失败说明，查到的内容一句没有）、**上下文压缩**（聊到几十轮就超出窗口报 400）、**权限拦截**（它要跑 `rm -rf ./src`，你连插手的机会都没有）、**中断**（`Ctrl+C` 后 `messages` 停在一个"有调用没结果"的非法状态）、**结构化输出**（你要 JSON，它回你一段"好的，我这就为您整理"）。

权限那条我想多说两句，因为它经常被一句"写进提示词不就行了"糊过去。其实是两件事挤在一起：

**第一件是边界**——工具能不能做到。`Read` 收到工作区外的绝对路径照读，`Write` 照写。提示词解决不了这件事：你在 `system_prompt` 里写十遍"不要访问工作区以外的文件"，它依然可能某次推理顺手看一眼。不是它想造反，是它**根本没有"工作区"这个参照系**，也就无从自检。工程上的正解叫路径归一化：

```python
ROOT = Path("./workspace").resolve()

def safe_path(p: str) -> Path:
    target = (ROOT / Path(p).expanduser()).resolve()   # ~、..、软链接全展开
    if not target.is_relative_to(ROOT):                # 绝对路径会顶掉 ROOT，靠这行拦
        raise PermissionError(f"{p} 不在工作区内")
    return target
```

注意 `ROOT / "/etc/passwd"` 的结果就是 `/etc/passwd`——右边的绝对路径直接覆盖左边，所以那行校验不是防御性冗余，是唯一的拦截点。而且这一层管得住走路径的读写工具，**管不住 `Bash`**（它收的是一个字符串，`cd /` 一句话就出去了，只能换执行环境）。

**第二件才是审批**——要不要做。同一个写操作落在 `./tmp` 和落在 `./src`，风险不是一回事，这是 `PermissionMode` 管的事。

两件都得有：**边界拦能力，审批拦意图。** 缺边界，一次误判就是既成事实；缺审批，边界之内那些"合法但不该做"的操作照样会发生。

### 5. `ReActConfig` 与三个常见错误

`ReActConfig` 一共五个字段，本章真正用得上的只有 `max_iters`（默认 50）。50 比大多数人以为的大得多，因为复杂任务确实要转很多圈——读十个文件、改五处代码、跑三次测试，五十轮并不夸张。但它**同时是成本开关**：每一轮都是一次 API 调用，撞上限后还有一次强制收尾，最坏情况就是 51 次请求。所以我示例里把它压到 10，不是因为需要 10 圈（两圈就完了），是留点余量。

三个常见错误：

- **以为 `reply()` 只调一次模型**：按"一次 reply = 一次 API 调用"估成本会低估得离谱。本章这个只有两个工具的小任务，已经调了 2 次模型。要么读 `reply.usage`，要么数 `MODEL_CALL_END` 的个数，两种对得上。
- **把 `TOOL_CALL_START` 当成"工具已经执行完了"**：它只表示模型发起了调用。工具可能还在跑（`TOOL_RESULT_START`）、可能停在权限确认上（`REQUIRE_USER_CONFIRM`）、也可能失败了（`TOOL_RESULT_END` 且 `state="error"`）。界面上这三个时刻应该显示不同状态。
- **在 `system_prompt` 里写"最多转三轮"**：模型对这类数量约束的执行力很弱，而 `max_iters` 是硬约束。**能用配置解决的，不要用提示词解决。**

## 三、复盘与下一章

到这两章结束，`hello-workbuddy` 新增的东西是：

| 路径 | 内容 |
|---|---|
| `code/ch03/tools.py` | 两个自定义工具 + `build_toolkit()`，供后面几章复用 |
| `code/ch03/schema_demo.py` | FunctionTool 翻译出的 schema，含三个反例（不花额度） |
| `code/ch03/list_tools.py` | 打印五个工具的工具清单（不花额度） |
| `code/ch03/main.py` | 三个问题实跑：时间、字数、FizzBuzz（Write + Bash） |
| `code/ch04/bare_loop.py` | 手写 ReAct 循环（直接用 OpenAI SDK），含历史骨架打印 |
| `code/ch04/main.py` | 框架版 + 事件时间线 + token 统计 |
| `code/ch04/concurrency_demo.py` | 并发开关对照实验 |

回头看，这两章其实在反复讲同一件事：**模型只负责"说要做什么"，真正做事的永远是你（框架）。** 想通了这一点，第 3 章的"工具描述就是说明书"和第 4 章的"循环在等一个 `tool_calls` 消失的信号"就都是同一句话的推论。

当然，两个坑还摆在那儿：`Read` 只读却也照读工作区外的文件；`Bash` 收到一个字符串，`safe_path` 根本拦不住它。下一章（第 5 章）换个做法——**先划一块地，再让工具都在这块地里跑**，把边界从"代码里的检查"变成"环境自带"。

专栏还在继续，下一篇接着往下搓。