"""词段表达式的声明与编译。"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, ModelWrapValidatorHandler, model_validator

from sr.core.compilation.classify import Classify, ClassifyCompiled, ClassifyCompiler
from sr.core.compilation.convert import Convert, ConvertCompiled, ConvertCompiler
from sr.core.compilation.transform import (
    Transform,
    TransformCompiled,
    TransformCompiler,
)

TokenUsage = Literal["transform", "convert"]


class Token(BaseModel):
    """name[=qualifier][:transform] 形式的词段声明。"""

    name: str
    qualifier: str | None
    transform: Transform

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="wrap")
    @classmethod
    def _parse_expression(
        cls, value: object, handler: ModelWrapValidatorHandler["Token"]
    ) -> "Token":
        """让字符串直接走 Token.__init__，其余交给 pydantic。"""
        if isinstance(value, str):
            return cls(value)
        if isinstance(value, dict) and "expression" in value:
            raise ValueError("词段请直接使用字符串，不支持 expression 包装")
        return handler(value)

    def __init__(self, expression: str) -> None:
        """解析词段表达式。

        Args:
            expression: ``name[=qualifier][:transform]``；qualifier 分别是捕获类别或转换器。
        Raises:
            TypeError: 表达式不是 str。
            ValueError: 名称不是合法标识符。
        """
        if not isinstance(expression, str):
            raise TypeError("词段必须是字符串")

        # 冒号前是名称和限定符，冒号后是加工链。
        declaration, _, transform = expression.partition(":")
        name, separator, qualifier = declaration.partition("=")
        name = name.strip()

        if not name.isidentifier():
            raise ValueError(f"非法词段名称：{name!r}，系统属性不能作为普通 token 使用")

        super().__init__(
            name=name,
            qualifier=qualifier if separator else None,
            transform=Transform(transform),
        )


@dataclass(frozen=True)
class TokenCompiled:
    """可应用加工、分类或转换的词段。"""

    name: str
    classify: ClassifyCompiled | None
    convert: ConvertCompiled | None = None
    transform: TransformCompiled | None = None

    def apply(self, text: str, convert: bool = False) -> object:
        """对文本应用加工链，并按需转换。

        Args:
            text: 待处理文本。
            convert: 为 True 且声明了转换器时返回值而非 str。
        Returns:
            加工后的文本或转换后的值。
        Raises:
            TypeError: text 不是 str，或加工结果不是 str。
        """
        if type(text) is not str:
            raise TypeError("词段输入必须是 str")
        if self.transform is not None:
            text = self.transform.clean(text)
        if convert and self.convert is not None:
            return self.convert.forward(text)
        return text

    def matches(self, char: str) -> bool:
        """判断字符是否属于词段类别。

        Args:
            char: 待判断的单个字符。
        Returns:
            命中类别时为 True。
        Raises:
            ValueError: convert 用途的词段没有字符类别。
        """
        if self.classify is None:
            raise ValueError("convert 词段不支持字符类别匹配")
        return self.classify.matches(char)


class TokenCompiler:
    """按用途把词段声明编译为捕获或转换产物。"""

    def __init__(self) -> None:
        """创建词段 DSL 所需的子编译器。"""
        self._classifiers = ClassifyCompiler()
        self._converters = ConvertCompiler()
        self._transforms = TransformCompiler()

    def compile(self, declaration: Token, usage: TokenUsage) -> TokenCompiled:
        """按用途编译词段。

        Args:
            declaration: 词段声明。
            usage: transform 用于模板捕获，convert 用于分组和拓展端口。
        Returns:
            TokenCompiled；convert 用途会附加转换器。
        Raises:
            ValueError: 忽略词段用于 convert，或用途未知。
        """
        if usage == "transform":
            return self._compile_transform(declaration)
        if usage == "convert":
            if declaration.name == "_":
                raise ValueError("忽略词段只能用于 parse 模板")
            return self._compile_convert(declaration)
        raise ValueError(f"未知词段用途：{usage!r}")

    def _compile_transform(self, declaration: Token) -> TokenCompiled:
        """编译捕获用词段；无 qualifier 时不限制字符类别。"""
        return TokenCompiled(
            name=declaration.name,
            classify=(
                self._classifiers.compile(Classify(declaration.qualifier))
                if declaration.qualifier is not None
                else ClassifyCompiled(())
            ),
            convert=None,
            transform=self._transforms.compile(declaration.transform),
        )

    def _compile_convert(self, declaration: Token) -> TokenCompiled:
        """编译转换用词段；无 qualifier 时不做类型转换。"""
        return TokenCompiled(
            name=declaration.name,
            classify=None,
            convert=(
                self._converters.compile(Convert(declaration.qualifier))
                if declaration.qualifier is not None
                else None
            ),
            transform=self._transforms.compile(declaration.transform),
        )
