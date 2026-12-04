"""Request-scoped MCP agent claims (revocation tenant checks)."""

from __future__ import annotations

from contextvars import ContextVar

_mcp_agent_claims: ContextVar[dict | None] = ContextVar('hosting_mcp_agent_claims', default=None)
# True only while an inner view runs after POST /mcp consumed an ask approval.
_mcp_approval_consumed: ContextVar[bool] = ContextVar('hosting_mcp_approval_consumed', default=False)


def set_mcp_agent_claims(claims: dict | None):
    return _mcp_agent_claims.set(claims)


def reset_mcp_agent_claims(token) -> None:
    _mcp_agent_claims.reset(token)


def current_mcp_agent_claims() -> dict | None:
    return _mcp_agent_claims.get()


def set_mcp_approval_consumed(active: bool):
    return _mcp_approval_consumed.set(active)


def reset_mcp_approval_consumed(token) -> None:
    _mcp_approval_consumed.reset(token)


def mcp_approval_consumed() -> bool:
    return _mcp_approval_consumed.get()
