"""One Lambda for every capabilities-gateway tool.

Entry point: ``capabilities_gateway.tools_lambda.handler``.

Event::

    {"tool": "<name>", "arguments": {...}}

Checklist tools also need ``"route": "deal"`` or ``"route": "vacancy"``.
That field is not an MCP argument. The gateway wrapper adds it.

``score_gcr`` is not a tool here. Skills are not tools here.
``ask_vacancy`` stays on the vacancy app. ``ask_prediction_agent`` forwards
to that app from this handler.
"""

from __future__ import annotations

import inspect
from typing import Any, Callable

from capabilities_gateway.checklist import apply_checklist
from capabilities_gateway.deal import tools as deal_tools
from capabilities_gateway.deal.tools import DEAL_TOOL_NAMES
from capabilities_gateway.vacancy_math import tools as vacancy_tools
from capabilities_gateway.vacancy_math.tools import VACANCY_TOOL_NAMES

_CHECKLIST = frozenset(
    {"create_plan", "update_plan", "update_plan_status", "reflection"}
)


def _accepted_kwargs(fn: Callable[..., Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """Keep only parameters the tool function accepts.

    The AgentCore gateway advertises one flat schema for every tool, so the
    model can send fields that belong to a different tool (e.g. ``building``
    on ``ask_prediction_agent``). Passing those through as ``**arguments``
    raises TypeError and AgentCore surfaces it as an internal error.
    """
    signature = inspect.signature(fn)
    if any(param.kind == param.VAR_KEYWORD for param in signature.parameters.values()):
        return dict(arguments)
    allowed = {
        name
        for name, param in signature.parameters.items()
        if param.kind in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY)
    }
    return {key: value for key, value in arguments.items() if key in allowed}


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """Dispatch one tool call. ``context`` is the Lambda context; local calls pass None."""
    del context
    if not isinstance(event, dict):
        raise TypeError("event must be an object")
    name = str(event.get("tool") or "").strip()
    arguments = event.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise TypeError("arguments must be an object")
    arguments = dict(arguments)
    # The deal app stamps the page-session rent roll. It is not stored here.
    roll = arguments.pop("roll", None)
    route = str(event.get("route") or "").strip()
    from capabilities_gateway.call_log import emit_tool_line
    from capabilities_gateway.deal import vault as deal_vault
    from capabilities_gateway.permits import identity_for

    identity = identity_for(route) if route in {"deal", "vacancy"} else "unknown"
    params = {"name": name, "arguments": arguments}
    token = deal_vault.set_snapshot(roll) if isinstance(roll, dict) else None
    try:
        try:
            result = dispatch(name, arguments, route)
        except Exception:
            emit_tool_line(identity, params, "error")
            raise
        emit_tool_line(identity, params, "ok" if _ok(result) else "error")
        return {"result": result}
    finally:
        if token is not None:
            deal_vault.reset_snapshot(token)


def _ok(result: Any) -> bool:
    if isinstance(result, str):
        try:
            import json

            parsed = json.loads(result)
        except json.JSONDecodeError:
            return True
        result = parsed
    if isinstance(result, dict):
        if result.get("ok") is False:
            return False
        error = result.get("error")
        if isinstance(error, str) and error.strip():
            return False
        if error not in (None, "", False):
            return False
    return True


def dispatch(name: str, arguments: dict[str, Any], route: str = "") -> Any:
    from capabilities_gateway.permits import tools_for

    if route in {"deal", "vacancy"} and name not in tools_for(route):
        raise ValueError(f"unknown tool: {name}")
    if name in _CHECKLIST:
        if route not in {"deal", "vacancy"}:
            raise ValueError("checklist route must be deal or vacancy")
        return apply_checklist(route, name, arguments)
    if name in DEAL_TOOL_NAMES:
        fn = getattr(deal_tools, name)
        return fn(**_accepted_kwargs(fn, arguments))
    if name in VACANCY_TOOL_NAMES:
        fn = getattr(vacancy_tools, name)
        return fn(**_accepted_kwargs(fn, arguments))
    raise ValueError(f"unknown tool: {name}")
