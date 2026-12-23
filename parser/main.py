"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Entry point for the parser service. Sets up database, Redis, MQTT, and worker pool.
Handles graceful shutdown on Ctrl+C / SIGTERM (from Docker container shutdown).
"""

import signal
import config
import state
import connections
import mqtt_handlers
from worker_pool import PartitionedWorkerPool
import logger

def signal_handler(signum, frame):
    """ This function is called when the program shuts down expectedly or not. 
        It sets the stop_event to signal the main loop to exit gracefully.
    """ 
    state.stop_event.set()

# Add any program stopping signals here.
signal.signal(signal.SIGINT, signal_handler)  # Ctrl+C
signal.signal(signal.SIGTERM, signal_handler) # Docker container shutdown

def cleanup():
    """ Cleanup all connections and stop the worker thread pool. """
    connections.cleanup_mqtt() # Disconnect from MQTT broker 
    
    pool = state.state.get("worker_pool") # Stop the worker thread pool
    if pool is not None:
        pool.stop(timeout=1.0) # Tell each thread to stop in 1 second
        state.state["worker_pool"] = None
    
    connections.cleanup_redis() # Disconnect from Redis server
    connections.cleanup_database() # Disconnect from MongoDB server

def main():
    """ Main entry point for the parser service. 
        Sets up database, Redis, MQTT, and worker pool. 
        Keeps program running until stopping signals are set or an exception occurs.
    """
    try:
        # Connect to database, auto retries
        # Only returns false if program shuts down before connection is established.
        # Program will exit if database connection cannot be established.
        if not connections.setup_database():
            return

        # Connect to Redis lazily, auto retries.
        connections.setup_redis()

        # Starts custom worker thread pool.
        pool = PartitionedWorkerPool(
            num_workers=config.PARSER_WORKERS,
            max_queue_per_worker=config.PARSER_QUEUE_MAX,
            handler_fn=mqtt_handlers.process_message,
        )
        pool.start()
        state.state["worker_pool"] = pool
        
        # Connect to MQTT, auto retries
        # Only returns false if program shuts down before connection is established.
        # Program will exit if MQTT connection cannot be established.
        if not connections.setup_mqtt():
            cleanup()
            return

        # Wait for shutdown signal.
        while not state.stop_event.is_set():
            state.stop_event.wait(timeout=1.0)

        cleanup()

    except Exception as e:
        logger.log_error("main", e)
        cleanup()

if __name__ == "__main__":
    main()