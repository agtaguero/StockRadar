"""Build the desktop operation table once, resolving each desk on the current bridge."""

from operator import attrgetter
from types import MappingProxyType


def build(*groups):
    actions = {}
    for names, handler in groups:
        if not callable(handler) or isinstance(names, str):
            raise TypeError("操作组需提供名称集合和处理函数")
        for key in names:
            if not isinstance(key, str) or not key:
                raise ValueError("操作名称为空")
            if key in actions:
                raise ValueError(f"重复登记操作 {key}")
            actions[key] = handler
    return MappingProxyType(actions)


def desk(fixed_path):
    # The path comes exclusively from the fixed table, never a channel message.
    # Switching libraries rebuilds the services and must not leave a bound method.
    resolve = attrgetter(fixed_path)

    def forward(bridge, op, data):
        return resolve(bridge).request(op, data)

    return forward
