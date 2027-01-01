"""Fair waiting line shared by every visitor on this server."""

import threading
from collections import deque
from contextlib import contextmanager


class TurnQueue:
    """First come, first served, with `slots` people served at once."""

    def __init__(self, slots=1):
        self._slots = slots
        self._line = deque()
        self._changed = threading.Condition()

    @contextmanager
    def turn(self, on_wait=None):
        """Hold a turn. on_wait(people_ahead) runs whenever the line moves up."""
        me, told = object(), None
        with self._changed:
            self._line.append(me)
        try:
            while True:
                with self._changed:
                    if self._line.index(me) < self._slots:
                        break
                    self._changed.wait(1.0)
                    ahead = self._line.index(me) - self._slots + 1
                # Outside the lock: Streamlit may stop the script here.
                if ahead > 0 and ahead != told and on_wait:
                    told = ahead
                    on_wait(ahead)
            yield
        finally:
            with self._changed:
                self._line.remove(me)
                self._changed.notify_all()


# Lives here because Streamlit re-runs app.py for every visitor, which would
# give each one a line of their own. Building is CPU work, so two at a time
# gets people out sooner than everyone at once.
BUILD_LINE = TurnQueue(slots=2)
