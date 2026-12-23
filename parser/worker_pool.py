"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Partitioned worker pool: fixed N threads with bounded per-partition deques.
Deterministic key hashing routes all messages for a given node_id to the same
worker thread (preserving per-node FIFO order) while processing distinct nodes
in parallel without unbounded thread creation.
"""

from collections import deque
import threading
import zlib
import logger


class _Partition:
    def __init__(self, maxlen):
        self.queue = deque(maxlen=maxlen)
        self.cond = threading.Condition()
        self.dropped = 0


class PartitionedWorkerPool:
    def __init__(self, num_workers, max_queue_per_worker, handler_fn):
        self.num_workers = max(1, num_workers)
        self.max_queue = max(50, max_queue_per_worker)
        self.handler_fn = handler_fn
        self._partitions = [_Partition(self.max_queue) for _ in range(self.num_workers)]
        self._threads = []
        self._running = False

    def start(self):
        if self._running:
            return
        self._running = True
        for idx in range(self.num_workers):
            t = threading.Thread(
                target=self._worker_loop,
                args=(idx,),
                name=f"parser-worker-{idx}",
                daemon=True,
            )
            t.start()
            self._threads.append(t)

    def submit(self, partition_key, item):
        """Enqueue item into the partition owned by partition_key. Never blocks."""
        idx = zlib.crc32(partition_key.encode("utf-8")) % self.num_workers
        part = self._partitions[idx]
        with part.cond:
            if len(part.queue) >= self.max_queue:
                part.dropped += 1
                if part.dropped == 1 or part.dropped % 100 == 0: # prevent log spam, but still log first and every 100th drop
                    logger.log_error(
                        f"worker_pool[{idx}]",
                        f"Buffer full ({self.max_queue}) during DB outage; dropped {part.dropped} oldest packet(s)",
                    )
            part.queue.append(item) # dequeue append will auto kick oldest message
            part.cond.notify()

    def _worker_loop(self, idx):
        part = self._partitions[idx]
        while True:
            with part.cond:
                while self._running and not part.queue:
                    part.cond.wait(timeout=0.5)
                if not self._running and not part.queue:
                    return
                item = part.queue.popleft()

            try:
                self.handler_fn(*item)
            except Exception as e:
                logger.log_error(f"worker_pool[{idx}]", e)

    def stop(self, timeout=5.0):
        self._running = False
        for part in self._partitions:
            with part.cond:
                part.cond.notify_all()
        for t in self._threads:
            t.join(timeout=timeout)
        self._threads.clear()