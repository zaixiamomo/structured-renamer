"""实验内核的错误边界。"""


class KernelError(RuntimeError):
    """内核契约错误。"""


class RuleError(KernelError):
    """规则声明或编译失败。"""


class BindingError(KernelError):
    """插件端口绑定失败。"""


class GraphError(KernelError):
    """依赖图不合法。"""


class ResolutionError(KernelError):
    """字段解析契约错误。"""
