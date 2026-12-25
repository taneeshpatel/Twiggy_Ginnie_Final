"""Fan-out of events to live SSE streams. A channel is a user id, "restaurant:<id>" or "admin".

In-process, so one server instance for now; Postgres LISTEN/NOTIFY would only
change this file. Publishing is safe from worker threads.
"""

import asyncio
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager


MAX_WAITING = 200


def _put(queue: asyncio.Queue, event: dict | None) -> None:
    """A browser that has stopped reading loses its stream instead of filling the memory. It loads everything again when it is back."""
    if queue.full():
        while not queue.empty():
            queue.get_nowait()
        event = None
    queue.put_nowait(event)


class EventBus:
    def __init__(self):
        # Dicts keep the order of arrival, which a set doesn't.
        self._queues: dict[str, dict[tuple[asyncio.AbstractEventLoop, asyncio.Queue], None]] = defaultdict(dict)

    def publish(self, channel: str, event: dict) -> None:
        for loop, queue in tuple(self._queues.get(channel, ())):
            if not loop.is_closed():
                loop.call_soon_threadsafe(_put, queue, event)

    def listeners(self, channel: str) -> int:
        return len(self._queues.get(channel, ()))

    def make_room(self, channel: str, most: int) -> None:
        """Ends the oldest streams of a channel until there is room for one more. An open tab among them connects again by itself."""
        while self.listeners(channel) >= most:
            loop, queue = entry = next(iter(self._queues[channel]))
            del self._queues[channel][entry]
            if not loop.is_closed():
                loop.call_soon_threadsafe(_put, queue, None)

    @contextmanager
    def subscribe(self, *channels: str) -> Iterator[asyncio.Queue]:
        entry = asyncio.get_running_loop(), asyncio.Queue(MAX_WAITING)
        for channel in channels:
            self._queues[channel][entry] = None
        try:
            yield entry[1]
        finally:
            for channel in channels:
                self._queues[channel].pop(entry, None)
                if not self._queues[channel]:
                    del self._queues[channel]
