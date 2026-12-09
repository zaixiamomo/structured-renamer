from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.http_client import JsonHttpClient
from sr.adapters.media_probe import FfprobeClient
from sr.adapters.rules import FormatCodec
from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.service import RenameService
from sr.configuration import Configuration
from sr.core.strategies.extenders import Lookup, Map
from sr.plugins import Domain, ExtenderResources, PluginCatalog


def assemble_application(
    configuration: Configuration | None = None,
) -> RenameService:
    """按配置组装 RenameService 及默认适配器。

    Args:
        configuration: 运行配置；省略时使用 Configuration() 的默认值。
    Returns:
        已绑定本地文件系统、YAML/JSON 编解码、状态存储和插件目录的服务。
    """
    configuration = configuration or Configuration()
    return RenameService(
        filesystem=LocalFileSystem(),
        codec=FormatCodec(),
        store=LocalStateStore(configuration.state_dir, StateCodec()),
        max_workers=configuration.max_workers,
        delimiters=configuration.template_delimiters,
        # 内置领域随进程提供，其余领域从 sr.plugins 入口发现。
        extenders=PluginCatalog.discover(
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
        ),
    )
