"""Tools, and the only path that runs them: arguments checked, repeats not repeated."""
import hashlib
import inspect
from dataclasses import dataclass
from typing import Callable

from .ledger import canonical
from .policy import Authority


class PreconditionError(ValueError):
    """The call was refused before the tool ran."""


@dataclass(frozen=True)
class Tool:
    name: str
    fn: Callable
    authority: Authority
    required_args: tuple = ()


class ToolProxy:
    def __init__(self):
        self.tools, self._done = {}, {}

    def register(self, tool):
        if tool.name in self.tools:
            raise ValueError(f"tool already registered: {tool.name}")
        if not isinstance(tool.authority, Authority):
            raise ValueError(f"tool needs an Authority: {tool.name}")
        self.tools[tool.name] = tool

    def call(self, name, args, idempotency_key):
        tool = self.tools.get(name)
        if tool is None:
            raise PreconditionError(f"unknown tool: {name}")
        missing = [a for a in tool.required_args if args.get(a) is None]
        if missing:
            raise PreconditionError(f"{name} is missing: {', '.join(missing)}")
        try:
            inspect.signature(tool.fn).bind(**args)
        except TypeError as error:
            raise PreconditionError(f"{name}: {error}") from error
        digest = hashlib.sha256(canonical(args).encode()).hexdigest()
        if idempotency_key in self._done:
            before = self._done[idempotency_key]
            if (before["tool"], before["args_sha256"]) != (name, digest):
                raise PreconditionError(f"idempotency key reused for a different call: {idempotency_key}")
            return {**before, "replayed": True}
        receipt = {"tool": name, "authority": tool.authority.name, "args_sha256": digest,
                   "idempotency_key": idempotency_key, "result": tool.fn(**args), "replayed": False}
        self._done[idempotency_key] = receipt
        return receipt
