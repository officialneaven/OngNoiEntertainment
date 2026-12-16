"""Kênh sự kiện máy chủ tới trình duyệt (Server-Sent Events)."""
import json
from queue import Empty, Queue
from threading import Lock
from typing import Generator

_subscribers: list[Queue] = []
_lock = Lock()


def subscribe() -> Queue:
    queue: Queue = Queue(maxsize=32)
    with _lock:
        _subscribers.append(queue)
    return queue


def unsubscribe(queue: Queue) -> None:
    with _lock:
        if queue in _subscribers:
            _subscribers.remove(queue)


def publish(event: str, data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False)
    with _lock:
        targets = list(_subscribers)
    for queue in targets:
        try:
            queue.put_nowait((event, payload))
        except Exception:
            pass


def stream(queue: Queue) -> Generator[str, None, None]:
    try:
        while True:
            try:
                event, payload = queue.get(timeout=15)
                yield f"event: {event}\ndata: {payload}\n\n"
            except Empty:
                yield ": giữ kết nối\n\n"
    finally:
        unsubscribe(queue)
