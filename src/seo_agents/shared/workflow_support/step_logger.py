"""Tiny step logger: timestamped lines so a run is easy to trace.

Everyone imports these three functions. start() begins a step and
returns a timer; done() ends it and prints how long it took.

Every line is also handed to the registered log listeners, so the structured agent run log
(shared/observability/agent_run_logger.py) records the same lines the terminal shows, without any call site changing:

    add_log_listener(listener)      listener(line_kind, text, seconds) is called for every line
    remove_log_listener(listener)
    write_line(message)             print one timestamped line WITHOUT telling the listeners (used by the listeners
                                    themselves, so a listener that prints can never trigger itself)

line_kind is one of LINE_MESSAGE (log), LINE_OPERATION_STARTED (start), LINE_OPERATION_FINISHED (done) or
LINE_OPERATION_FAILED (progress block that raised); `seconds` is the duration for the last two, else None.
"""

import time
from contextlib import contextmanager
from threading import Event, Thread

LINE_MESSAGE = 'message'
LINE_OPERATION_STARTED = 'operation_started'
LINE_OPERATION_FINISHED = 'operation_finished'
LINE_OPERATION_FAILED = 'operation_failed'

LOG_LISTENERS = []   # callables (line_kind, text, seconds); see add_log_listener()


def add_log_listener(listener):
    """Call `listener(line_kind, text, seconds)` for every line logged from now on (no duplicates)."""
    if listener not in LOG_LISTENERS:
        LOG_LISTENERS.append(listener)


def remove_log_listener(listener):
    if listener in LOG_LISTENERS:
        LOG_LISTENERS.remove(listener)


def notify_log_listeners(line_kind, text, seconds=None):
    """Hand one line to every listener. A listener that raises is ignored: logging must never stop the run."""
    for listener in list(LOG_LISTENERS):
        try:
            listener(line_kind, text, seconds)
        except Exception:  # noqa: BLE001 - observability is best effort; the pipeline keeps running
            continue


def local_clock_time():
    """Current local time as HH:MM:SS (for log lines)."""
    return time.strftime("%H:%M:%S")


def write_line(message):
    """Print one timestamped line (listeners are not told)."""
    print("[" + local_clock_time() + "] " + message, flush=True)


def log(message):
    write_line(message)
    notify_log_listeners(LINE_MESSAGE, message)


def start(name):
    write_line("START " + name)
    notify_log_listeners(LINE_OPERATION_STARTED, name)
    return time.time()


def done(name, begun):
    took = round(time.time() - begun, 1)
    write_line("DONE " + name + " (" + str(took) + "s)")
    notify_log_listeners(LINE_OPERATION_FINISHED, name, took)


@contextmanager
def progress(name, interval=15):
    """Show that a blocking operation is still active, without claiming progress."""
    begun = start(name)
    stopped = Event()

    def heartbeat():
        while not stopped.wait(interval):
            log(name + ': waiting (' + str(round(time.time() - begun, 1)) + 's elapsed)')

    worker = Thread(target=heartbeat, daemon=True)
    worker.start()
    try:
        yield
    except BaseException:
        stopped.set()
        worker.join()
        took = round(time.time() - begun, 1)
        write_line('FAILED ' + name + ' (' + str(took) + 's)')
        notify_log_listeners(LINE_OPERATION_FAILED, name, took)
        raise
    else:
        stopped.set()
        worker.join()
        done(name, begun)
