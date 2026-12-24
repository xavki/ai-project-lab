"""Auxiliary model capabilities (research, debug, security pre-check, summarization).

A capability is a single-shot worker, not an agent: it never writes files, runs commands or talks
to a provider directly (always ProviderChain -> provider). Every capability is disabled by default;
a disabled capability does not read, validate or health-check its provider configuration.
"""

from .base import (
    CAPABILITIES,
    Availability,
    Capabilities,
    Capability,
    CapabilityResult,
    WorkerSchema,
    read_only_tools,
    untrusted_block,
)

__all__ = ["CAPABILITIES", "Availability", "Capabilities", "Capability", "CapabilityResult", "WorkerSchema",
           "read_only_tools", "untrusted_block"]
