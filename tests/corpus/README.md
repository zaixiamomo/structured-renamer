# 真实语料

这里放人工确认过终态的文件名。规格用例证明“文档承诺成立”，语料用例证明“现实样本仍落在预期类别”。

## 添加样本

在 `cases.yaml` 追加一项：

```yaml
- name: 简短编号或来源
  rule: |
    name: corpus
    parse:
      - template: "{title} - {index=digits}"
    render:
      - template: "{index:zpad(3)}_{title}"
  stem: "Show - 01"
  suffix: ".mkv"
  outcome: renamed
  result: "001_Show"
  gaps: []
  source: "真实目录/季节 1"
```

约定：

- `outcome` 只能是 `renamed`、`blocked`、`failed`、`unmatched`。
- `result` 只在 `renamed` 时填写，表示不含后缀的名称主体。
- `gaps` 只在 `blocked` 时填写，按 `[字段, 问题代码]` 写。
- `source` 写样本来源，便于以后复核。
- 只收录人工确认过终态的样本；不要把当前实现跑出来的结果直接粘进来。

## 扩展方式

- 先按真实样本的形态分组，再为每组补一个代表。
- 变异只用来扩展输入，期望类别由构造方式决定。
- 新变异如果产生新的终态类别，先人工确认，再加入 `cases.yaml`。
