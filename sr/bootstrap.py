from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.http_client import JsonHttpClient
from sr.adapters.kernel import KernelCodec, KernelEngine
from sr.adapters.legacy import FormatCodec, LegacyEngine
from sr.adapters.legacy.bridge import ExtenderCatalog
from sr.adapters.legacy.plugins import Domain, ExtenderResources, PluginCatalog
from sr.adapters.media_probe import FfprobeClient
from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.planner import Planner
from sr.application.service import RenameService
from sr.configuration import Configuration
from sr.core.strategies.extenders import Lookup, Map
from sr.kernel import assemble_engine


def _discover_catalog(configuration: Configuration) -> PluginCatalog:
    """发现内置与入口点提供的旧插件能力。"""
    return PluginCatalog.discover(
        (Domain(name="builtin", extenders=(Map, Lookup)),),
        resources=ExtenderResources(
            http=JsonHttpClient(
                timeout=configuration.http_timeout,
                user_agent=configuration.http_user_agent,
                min_interval=configuration.http_min_interval,
            ),
            media=FfprobeClient(
                executable=configuration.ffprobe_executable,
                timeout=configuration.ffprobe_timeout,
            ),
        ),
    )


def build_service(configuration: Configuration | None = None) -> RenameService:
    """按配置组装服务；引擎选择只在这里发生。

    Args:
        configuration: 运行配置；省略时使用 Configuration() 的默认值。
    Returns:
        绑定所选内核、本地文件系统、状态存储和插件目录的服务。
    Raises:
        ValueError: 配置了未知内核。
    """
    configuration = configuration or Configuration()
    if configuration.engine == "legacy":
        return _legacy_service(configuration)
    return _kernel_service(configuration)


def assemble_application(configuration: Configuration | None = None) -> RenameService:
    """按配置组装默认服务，保持既有调用入口。"""
    return build_service(configuration)


def assemble_kernel_application(
    configuration: Configuration | None = None,
) -> RenameService:
    """按配置组装显式使用新内核的服务。"""
    return _kernel_service(configuration or Configuration())


def assemble_legacy_application(
    configuration: Configuration | None = None,
) -> RenameService:
    """按配置组装旧内核回退服务。"""
    return _legacy_service(configuration or Configuration())


def service_for(
    engine: str, configuration: Configuration | None = None
) -> RenameService:
    """按任务记录的内核标记组装服务。"""
    if engine == "legacy":
        return assemble_legacy_application(configuration)
    if engine == "kernel":
        return assemble_kernel_application(configuration)
    raise ValueError(f"未知规则内核：{engine}")


def _kernel_service(configuration: Configuration) -> RenameService:
    """组装新内核服务。"""
    filesystem = LocalFileSystem()
    codec = KernelCodec()
    catalog = ExtenderCatalog(_discover_catalog(configuration))
    engine = KernelEngine(codec, assemble_engine(catalog=catalog))
    return RenameService(
        filesystem,
        codec,
        LocalStateStore(configuration.state_dir, StateCodec()),
        planner=Planner(filesystem, engine),
    )


def _legacy_service(configuration: Configuration) -> RenameService:
    """组装旧内核服务。"""
    filesystem = LocalFileSystem()
    codec = FormatCodec()
    engine = LegacyEngine(
        codec,
        extenders=_discover_catalog(configuration),
        delimiters=configuration.template_delimiters,
        max_workers=configuration.max_workers,
    )
    return RenameService(
        filesystem,
        codec,
        LocalStateStore(configuration.state_dir, StateCodec()),
        planner=Planner(filesystem, engine),
    )
