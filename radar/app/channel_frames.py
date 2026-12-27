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

    def _personal(self, event):
        """Viewport events may refer to a state baseline, but must never advance it."""
        owner = event.get("state") or event
        book = owner.get("personal50") or {}
        previous = self.rows.get("personal")
        current = book.get("quotes")
        if (
            not previous
            or not current
            or book.get("mode") != self.mode
            or min(len(current), len(previous)) < self.THRESHOLD
        ):
            return event
        cap = min(len(current) // 4, 1500)
        drop = previous.keys() - current.keys()
        if len(drop) > cap:
            return event
        updates = {}
        for c, row in current.items():
            if previous.get(c) != row:
                updates[c] = row
                if len(updates) + len(drop) > cap:
                    return event
        delta = dict(base=self.serial, updates=updates, drop=sorted(drop), count=len(current))
        small = book.copy()
        del small["quotes"]
        if owner is event:
            return dict(event, personal50=small, personalDelta50=delta)
        return dict(event, state=dict(owner, personal50=small), personalDelta50=delta)

    def pack(self, event):
        """Keep the full state internally and send sparse changes to an opt-in desktop client."""
        if not self.enabled:
            return event
        if not isinstance(event.get("state"), dict):
            return self._personal(event) if "personal50" in event else event
        state = event["state"]
        mode = state.get("mode")
        if mode != self.mode:
            self.reset()
        arrays = {key: state[key] for key in self.COLUMNS if isinstance(state.get(key), list)}
        complete = len(arrays) == len(self.COLUMNS)
        for key in ("watch", "positions"):
            if isinstance(state.get(key), list):
                arrays[key] = state[key]
        if not complete or max(map(len, arrays.values())) < self.THRESHOLD:
            self.reset()
            return event
        event = self._personal(event)
        packed = event["state"].copy()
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
        base = self.serial if changes or "personalDelta50" in event else 0
        if book := state.get("personal50"):
            arrays["personal"] = book.get("quotes", {})
        self.rows = arrays
        self.mode = mode
        self.serial += 1
        return dict(event, state=packed, frame50=dict(base=base, id=self.serial, changes=changes))
