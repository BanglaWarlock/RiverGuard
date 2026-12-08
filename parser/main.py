"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.
"""

import signal
import config
import state
import connections
import mqtt_handlers
from worker_pool import PartitionedWorkerPool
import logger


def signal_handler(signum, frame):
    state.stop_event.set()


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def cleanup():
    connections.cleanup_mqtt()
    pool = state.state.get("worker_pool")
    if pool is not None:
        pool.stop(timeout=5.0)
        state.state["worker_pool"] = None
    connections.cleanup_redis()
    connections.cleanup_database()


def main():
    try:
        # 1. Database is REQUIRED (retries automatically until MongoDB is reachable).
        if not connections.setup_database():
            return

        # 2. Redis is OPTIONAL (auto-reconnects lazily if down at startup).
        connections.setup_redis()

        # 3. Start fixed partitioned worker pool before subscribing to MQTT.
        pool = PartitionedWorkerPool(
            num_workers=config.PARSER_WORKERS,
            max_queue_per_worker=config.PARSER_QUEUE_MAX,
            handler_fn=mqtt_handlers.process_message,
        )
        pool.start()
        state.state["worker_pool"] = pool

        # 4. MQTT is REQUIRED (retries automatically until broker is reachable).
        if not connections.setup_mqtt():
            cleanup()
            return

        # 5. Wait for shutdown signal.
        while not state.stop_event.is_set():
            state.stop_event.wait(timeout=1.0)

        cleanup()

    except Exception as e:
        logger.log_error("main", e)
        cleanup()


if __name__ == "__main__":
    main()