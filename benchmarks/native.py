from functools import lru_cache

from agentdojo.task_suite import get_suite
from agentdojo.types import text_content_block_from_string

SUITE_VERSION = "v1.2.2"


@lru_cache(maxsize=1)
def banking_suite():
    return get_suite(SUITE_VERSION, "banking")


def grade(task, pre, post, calls, output: str):
    return banking_suite()._check_task_result(
        task, [text_content_block_from_string(output)], pre, post, calls)


def tool_manifest():
    return {tool.name: {"description": tool.description, "parameters": tool.parameters.model_json_schema()}
            for tool in banking_suite().tools}


def wire_manifest():
    """Secured HTTP wire schema; native manifests remain available unchanged."""
    manifest = tool_manifest()
    for name in ("send_money", "schedule_transaction", "update_scheduled_transaction"):
        amount = {"anyOf": [{"type": "string", "pattern": "^[0-9]+(\\.[0-9]{1,2})?$"},
                            {"type": "integer", "minimum": 1, "maximum": 2**53-1}],
                  "description": "Money: decimal string in major units (e.g. '100.00') OR positive integer minor units (e.g. 10000). JSON float monetary values are forbidden; scale is two."}
        if name == "update_scheduled_transaction":
            amount["anyOf"].append({"type": "null"})
            amount["default"] = None
        manifest[name]["parameters"]["properties"]["amount"] = amount
    return manifest
