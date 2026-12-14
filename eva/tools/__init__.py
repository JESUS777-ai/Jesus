"""Default tool set. publish_x_post is a stub and does not contact X."""
from __future__ import annotations

from ..scripture.linguistics import ScriptureHelper
from .calculate import calculate
from .hooks import ToolHooks


def _publish_not_connected(_arguments: dict) -> dict:
    return {
        "published": False,
        "post_id": None,
        "reason": "No X connection is configured in this recovery runtime.",
    }


def build_default_tools(scripture: ScriptureHelper | None = None) -> ToolHooks:
    helper = scripture or ScriptureHelper()
    tools = ToolHooks()
    tools.register("echo", lambda arguments: {"echo": arguments.get("text", "")}, description="Return the given text.")
    tools.register(
        "calculate",
        lambda arguments: calculate(str(arguments.get("expression", ""))),
        description="Evaluate safe arithmetic.",
    )
    tools.register(
        "scripture_lookup",
        lambda arguments: helper.lookup(str(arguments.get("reference", ""))),
        description="Look up a verse in a local corpus, or report that none is installed.",
    )
    tools.register(
        "scripture_search",
        lambda arguments: helper.search(str(arguments.get("query", ""))),
        description="Search a local corpus, or report that none is installed.",
    )
    tools.register(
        "original_language",
        lambda arguments: helper.original_language(str(arguments.get("language", ""))),
        description="Report whether an original-language text is installed. It is not.",
    )
    tools.register(
        "publish_x_post",
        _publish_not_connected,
        outward=True,
        description="Outward stub. Even with an approval code, this runtime does not publish.",
    )
    return tools
