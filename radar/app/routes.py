"""Build the desktop operation table once, resolving each desk on the current bridge."""

from operator import attrgetter
from types import MappingProxyType


def owners(*groups):
    """Index fixed names once, independent of the currently open profile."""
    actions = {}
    for names, handler in groups:
        if handler is None or isinstance(names, str):
            raise TypeError("操作组需提供名称集合和归属对象")
        for key in names:
            if not isinstance(key, str) or not key:
                raise ValueError("操作名称为空")
            if key in actions:
                raise ValueError(f"重复登记操作 {key}")
            actions[key] = handler
    return MappingProxyType(actions)


def build(*groups):
    if not all(callable(handler) for _, handler in groups):
        raise TypeError("操作组需提供处理函数")
    return owners(*groups)


def desk(fixed_path):
    # The path comes exclusively from the fixed table, never a channel message.
    # Switching libraries rebuilds the services and must not leave a bound method.
    resolve = attrgetter(fixed_path)

    def forward(bridge, op, data):
        return resolve(bridge).request(op, data)

    return forward


def core_request(module):
    """Resolve a stateless service on the requesting desk's current library."""

    def forward(desk, op, data):
        return module.request(desk.b.core, op, data)

    return forward
