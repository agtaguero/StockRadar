"""Reduce repeated WebChannel payloads. Only ordered push events participate in the stream."""


class Stream:
    THRESHOLD = 500
    COLUMNS = ("quotes", "signals")

    def __init__(self):
        self.enabled = False
        self.serial = 0
        self.reset()

    def reset(self):
        self.mode = None
        self.rows = {}

    def initial(self, state):
        """Seed the common quote baseline with the required initial full desktop response."""
        self.reset()
        frame = self.pack(dict(state=state)).get("frame50")
        if frame:
            return dict(state, initialFrame50=frame["id"])
        return state

    def pack(self, event):
        """Keep the full state internally and send sparse changes to an opt-in desktop client."""
        if not self.enabled or not isinstance(event.get("state"), dict):
            return event
        state = event["state"]
        mode = state.get("mode")
        if mode != self.mode:
            self.reset()
        arrays = {key: state[key] for key in self.COLUMNS if isinstance(state.get(key), list)}
        if len(arrays) != len(self.COLUMNS) or max(map(len, arrays.values())) < self.THRESHOLD:
            self.reset()
            return event
        packed = state.copy()
        changes = {}
        for key, rows in arrays.items():
            old = self.rows.get(key)
            if old is None or len(rows) < self.THRESHOLD or len(rows) != len(old):
                continue
            # Compare the complete immutable snapshot rows. This includes time, quality,
            # source, missing fields, reordering and the effective labels of identical prices.
            delta = []
            maximum = min(len(rows) // 4, 1500)
            for i, (a, b) in enumerate(zip(old, rows)):
                if a != b:
                    delta.append((i, b))
                    if len(delta) > maximum:
                        break
            else:
                changes[key] = delta
                del packed[key]
        base = self.serial if changes else 0
        self.rows = arrays
        self.mode = mode
        self.serial += 1
        return dict(event, state=packed, frame50=dict(base=base, id=self.serial, changes=changes))
