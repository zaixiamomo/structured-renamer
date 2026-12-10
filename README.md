# structured-renamer

结构化批量重命名工具：通过 YAML 或 JSON 规则从文件名中提取字段，再组合成统一的新名称，支持计划、人工决策、执行、撤销与重做。

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> 0.x alpha：CLI、YAML/JSON 规则、状态格式和插件 API 可能变化。

## 示例

一个最小示例，仅演示字段换位、序号补零和空格替换：

```text
examples
├── Alpha - 1 - Sample A.txt   ->  001_Alpha_Sample_A.txt
├── Alpha - 12 - Sample B.txt  ->  012_Alpha_Sample_B.txt
└── Beta - 3 - Sample C.txt    ->  003_Beta_Sample_C.txt
```

`rule.yaml`：

```yaml
name: example
parse:
  - template: "{category} - {index} - {title}"
render:
  - template: "{index:zpad(3)}_{category}_{title:replace(' ', '_')}"
```

`parse` 提取 `category`、`index` 和 `title`；`render` 将序号移到最前面，用 `zpad(3)` 补齐三位，用 `replace(' ', '_')` 替换标题中的空格，再以 `_` 连接字段。最后一个后缀自动保留。

同一条规则也可以写成 JSON：

```json
{
  "name": "example",
  "parse": [
    {"template": "{category} - {index} - {title}"}
  ],
  "render": [
    {"template": "{index:zpad(3)}_{category}_{title:replace(' ', '_')}"}
  ]
}
```

规则文件按内容自动识别：顶层是合法 JSON 对象时按 JSON 解析，否则按 YAML 解析。JSON 外层字符串使用双引号，内层 `transform`、`condition` 等表达式优先使用单引号，可以避免大量 `\"` 转义。完整对照示例见 `tests/templates/rule.yaml` 与 `tests/templates/rule.json`。

## 模板定界符与转义

模板定界符是全局配置，默认 `{` 和 `}`，两者不能相同；规则文件里不能再写 `open` / `close`。当前通过 `Configuration.template_open` / `template_close` 配置。`/` 预留给后续路径功能，`\` 是转义符。

文件名中需要原样匹配这些保留字符时，在模板里写：

| 字符 | 写法 |
| --- | --- |
| `{` | `\{` |
| `}` | `\}` |
| `/` | `\/` |
| `\` | `\\` |

例如 `Show \{v2\} - {index=digits}` 可以匹配 `Show {v2} - 01`。YAML 中可以用单引号保留反斜杠；JSON 字符串需要写成 `\\{` 和 `\\}`。

把这些文件和规则保存到同一目录后，先创建任务：

```powershell
sr plan --dir examples --rule rule.yaml
```

确认计划后执行：

```powershell
sr apply
```

## 核心流程

```text
sr plan   扫描目录，创建任务和改名计划
sr edit   填写任务的人工决策
sr apply  执行当前可执行的文件
```

`plan` 不会移动文件。只有 `apply` 会修改文件。任务中的决策属于该任务本身，不会影响其他任务；任务执行后，决策会随任务历史一起冻结。

省略任务 ID 时，`edit`、`apply`、`undo`、`show`、`discard` 使用当前目录最新的匹配任务。`--dir` 默认当前目录。

## 可运行样例

仓库自带一组测试样例，覆盖基础改名、阻断与人工决策、解析分支具体度、渲染条件、插件命中与未命中、未匹配、名称未变化和目标冲突。

`powershell
powershell -ExecutionPolicy Bypass -File examples/run.ps1
`

脚本会先把样例复制到临时目录再执行，不会修改仓库中的原始文件；状态目录也放在临时目录。

## 安装

需要 Python 3.10+、Git 和 uv。

从源码安装：

```powershell
git clone https://github.com/zaixiamomo/structured-renamer.git
cd structured-renamer
uv tool install . --force --reinstall
sr --version
```

更新本地源码后如果版本号不变，使用 `--reinstall --no-cache` 避免复用旧 wheel：

```powershell
uv tool install . --force --reinstall --no-cache
```

卸载：

```powershell
uv tool uninstall structured-renamer
```

## 命令

```powershell
sr plan [--dir DIRECTORY] --rule RULE_FILE [--legacy] [--json] [--no-color]
sr edit [ID] [--print | --stdin] [--json] [--no-color]
sr apply [ID] [--json] [--no-color]
sr undo [ID] [--no-color]
sr redo [ID] [--no-color]
sr list [--dir DIRECTORY] [--json] [--no-color]
sr show [ID] [--json] [--check] [--no-color]
sr discard [ID] [--no-color]
```

- `plan`：扫描目录并保存一个待执行任务，输出任务 ID 和改名树；默认使用新内核，`--legacy` 回退旧内核
- `edit`：打开决策表；`--print` 只打印，`--stdin` 从标准输入读取
- `apply`：执行任务中所有当前可执行的文件，失败和待决策文件保留
- `undo`：撤销任务中已执行的文件；中断任务会先恢复到旧名
- `redo`：重做已撤销任务；中断任务会继续到新名
- `list`：从新到旧列出任务
- `show`：查看任务详情；`--check` 按就绪状态返回退出码
- `discard`：丢弃尚未执行的任务

`--json` 只把 JSON 写到标准输出，提示和错误写到标准错误，便于脚本处理。

`--no-color` 关闭彩色输出，默认按终端能力自动判断。

## 人工决策

当规则声明了字段来源策略，某些文件可能因为缺少必要来源或来源冲突而进入阻断状态。`plan` 和 `show` 会列出这些待决策项：

```text
Episode One.txt  ->  阻断：missing（缺少必要来源：bangumi）
```

运行：

```powershell
sr edit
```

会打开类似下面的决策表：

```yaml
# 任务 814cc6c6（待执行）
# 只填写冒号后的值；留空表示暂不处理。
# 保存退出后运行：sr apply 814cc6c6

"C:\\anime\\Episode One.txt":
  # 缺少必要来源：bangumi
  title: ""

"C:\\anime\\Episode Two.txt":
  # 来源冲突：bangumi=Episode 02, filename=Episode Two
  title: ""
```

在冒号后填写值并保存：

```yaml
"C:\\anime\\Episode One.txt":
  title: "Episode 01"
```

然后运行：

```powershell
sr apply
```

决策表只接受当前任务中待决策的字段；已执行文件的决策不能再修改。留空或删除某一行表示清除该项决策。

编辑器按 `SR_EDITOR`、`VISUAL`、`EDITOR` 的顺序读取，Windows 默认使用 `notepad`，其他平台默认使用 `vi`。使用 VS Code 时请配置 `code --wait`，否则命令会在保存前返回。

脚本可以直接读写同一份决策表：`sr edit --print` 导出，`sr edit --stdin` 导入。请保持文件为 UTF-8 编码，并在 PowerShell 中确认管道编码与 Python 读取编码一致。

## 部分执行

`apply` 会执行所有当前可执行的文件，不会因为个别文件有问题而停止整批。剩余文件分为两类：

- 阻断：缺少人工决策，运行 `sr edit` 补齐后再次 `sr apply`
- 失败：未匹配规则、目标非法、源文件变化或改名失败

```text
文件总数：3  |  成功：1  |  待执行：1  |  阻断：1
```

退出码：

| 退出码 | 含义 |
|---|---|
| 0 | 成功，没有失败或待决策项 |
| 1 | 存在执行失败 |
| 2 | 参数错误 |
| 3 | `plan`、`apply` 或 `show --check` 发现仍有待决策项；`edit` 保存成功仍返回 0 |
| 130 | 用户中断 |

## 任务状态

| 状态 | 含义 |
|---|---|
| 待执行 | 已计划，尚未移动文件 |
| 部分完成 | 部分文件已执行，仍有待执行、阻断或失败 |
| 已完成 | 所有可执行文件已完成 |
| 已撤销 | 已执行文件已恢复旧名，可重做 |
| 未完成 | 执行中断，需要 `undo` 或 `redo` 恢复 |

`list` 显示状态、8 位短 ID、本地时间和目录。`show` 显示完整改名树、人工决策和下一步命令。

## 适用范围

- 目前支持 Windows
- 只重命名普通文件；目录会递归遍历，但不会被改名；符号链接会跳过
- 只做同目录改名，不跨目录、不跨磁盘
- 规则文件本身不会被扫描为待改名文件
- 可在规则的 `fields` 中声明字段允许与必要的来源；来源冲突、缺失或探测失败时，该文件进入阻断状态而不是静默取一个值
- 人工决策属于任务，不写入全局事实；新任务不会继承旧任务的决策

## 状态存储

状态默认保存在用户应用数据目录，可用 `SR_STATE_DIR` 指定。状态目录不能放在待改名目录内。同时只能执行一个任务；计划任务可以并存。

## 插件

支持安装插件扩展规则能力。准备主项目和插件源码，将两者安装到同一个工具环境：

```powershell
uv tool install "D:\path\to\structured-renamer" --with "D:\path\to\plugin"
```

安装后即可在规则的 `extensions` 中使用插件声明的能力名称。

编写自己的插件可参考 `sr/plugin（插件契约）与 sr/adapters/legacy/plugins（旧内核发现）` 的注册实现，以及下面的参考插件仓库。

> 参考插件仓库：[sr-plugin-anime](https://github.com/zaixiamomo/sr-plugin-anime)，提供番剧领域相关能力。

## License

[MIT](LICENSE)
