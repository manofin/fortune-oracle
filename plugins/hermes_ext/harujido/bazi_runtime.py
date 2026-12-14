"""Bounded Node runtimes for web daily calculations, without profile caching.

Only executable/script identity and idle child handles survive a call. Each pipe
has one owner until its complete response, and a failure destroys that child.
The original one-shot bridge remains the default outside the explicit scope.
"""
from __future__ import annotations

import atexit
from contextlib import contextmanager
from contextvars import ContextVar
import os
import json
from pathlib import Path
import selectors
import subprocess
import threading
import time

_enabled = ContextVar("harujido_bazi_runtime", default=False)
_MAX_WORKERS = 4
_IDLE_SECONDS = 30.0
_SUPPORTS_PIPES = os.name == "posix"


@contextmanager
def reuse_runtime():
    token = _enabled.set(True)
    try:
        yield
    finally:
        _enabled.reset(token)


def enabled():
    return _enabled.get()


def _identity(path):
    try:
        stat = Path(path).stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns
    except OSError:
        return None


class _Worker:
    def __init__(self, key, command, cwd, env):
        self.key = key
        self.idle_since = 0.0
        self.stop_lock = threading.Lock()
        self.process = subprocess.Popen(
            [*command, "--worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, cwd=cwd, env=env, bufsize=0,
        )
        os.set_blocking(self.process.stdin.fileno(), False)
        os.set_blocking(self.process.stdout.fileno(), False)

    def abort(self):
        with self.stop_lock:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait()

    def close(self):
        self.abort()
        self.process.stdin.close()
        self.process.stdout.close()

    def exchange(self, raw, deadline, limit, command, timeout):
        pending = memoryview((raw + "\n").encode())
        output = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdin, selectors.EVENT_WRITE)
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                ready = selector.select(remaining)
                if not ready:
                    raise subprocess.TimeoutExpired(command, timeout)
                for key, _ in ready:
                    if key.fileobj is self.process.stdin:
                        written = os.write(key.fd, pending)
                        pending = pending[written:]
                        if not pending:
                            selector.unregister(self.process.stdin)
                    else:
                        chunk = os.read(key.fd, min(4096, limit + 1 - len(output)))
                        if not chunk:
                            raise OSError("bazi runtime closed its response pipe")
                        output.extend(chunk)
                        if len(output) > limit:
                            # The caller's original stdout guard creates the error.
                            return subprocess.CompletedProcess(command, 0, output.decode("utf-8", "replace"), ""), False
                        if b"\n" in chunk:
                            if not output.endswith(b"\n") or output.count(b"\n") != 1:
                                raise OSError("bazi runtime emitted an invalid response frame")
                            text = output.decode("utf-8", "replace")
                            try:
                                data = json.loads(text)
                                reusable = isinstance(data, dict) and type(data.get("ok")) is bool
                            except ValueError:
                                reusable = False
                            return subprocess.CompletedProcess(command, 0, text, ""), reusable


class _Pool:
    def __init__(self, capacity=_MAX_WORKERS, idle_seconds=_IDLE_SECONDS):
        self.capacity = capacity
        self.idle_seconds = idle_seconds
        self.condition = threading.Condition()
        self.workers = set()
        self.idle = []
        self.closed = False
        self.reaper = None

    def _reap_idle(self):
        while True:
            expired = []
            with self.condition:
                if self.closed:
                    return
                now = time.monotonic()
                for worker in self.idle[:]:
                    if now - worker.idle_since >= self.idle_seconds:
                        self.idle.remove(worker)
                        self.workers.remove(worker)
                        expired.append(worker)
                if not expired:
                    if not self.workers:
                        self.reaper = None
                        return
                    delay = min((worker.idle_since + self.idle_seconds - now
                                 for worker in self.idle), default=self.idle_seconds)
                    self.condition.wait(max(0.001, delay))
                    continue
                self.condition.notify_all()
            for worker in expired:
                worker.close()

    def run(self, command, raw, cwd, env, timeout, limit):
        deadline = time.monotonic() + timeout
        # No birth fields, input JSON, or output values are part of this key.
        script = Path(command[1])
        module = script.parent / "node_modules" / "lunar-javascript"
        key = (tuple(command), cwd, tuple(sorted(env.items())), _identity(script),
               _identity(module / "lunar.js"), _identity(module / "package.json"))
        worker = None
        reusable = False
        try:
            with self.condition:
                while worker is None:
                    if self.closed:
                        raise OSError("bazi runtime is closed")
                    while self.idle:
                        candidate = self.idle.pop()
                        if candidate.key == key and candidate.process.poll() is None:
                            worker = candidate
                            break
                        self.workers.remove(candidate)
                        candidate.close()
                    if worker is not None:
                        break
                    if len(self.workers) < self.capacity:
                        worker = _Worker(key, command, cwd, env)
                        self.workers.add(worker)
                        if self.reaper is None:
                            self.reaper = threading.Thread(target=self._reap_idle, daemon=True,
                                                           name="harujido-bazi-idle")
                            self.reaper.start()
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not self.condition.wait(remaining):
                        raise subprocess.TimeoutExpired(command, timeout)
            result, reusable = worker.exchange(raw, deadline, limit, command, timeout)
            return result
        finally:
            if worker is not None:
                with self.condition:
                    if reusable and not self.closed and worker.process.poll() is None:
                        self.idle.append(worker)
                        worker.idle_since = time.monotonic()
                    else:
                        self.workers.discard(worker)
                        worker.close()
                    self.condition.notify_all()

    def close(self):
        with self.condition:
            self.closed = True
            idle, self.idle = self.idle, []
            for worker in idle:
                self.workers.remove(worker)
            active = list(self.workers)
            self.condition.notify_all()
        for worker in idle:
            worker.close()
        # Let each active caller own/close its descriptors after EOF. Closing a
        # descriptor underneath another thread's selector can hide that wakeup.
        for worker in active:
            worker.abort()
        if self.reaper is not None and self.reaper is not threading.current_thread():
            self.reaper.join(timeout=2)


_pool = _Pool()


def _after_fork():
    global _pool
    # In a forked WSGI worker, close inherited descriptors without signalling or
    # reaping children owned by the parent process. Locks/threads are also fresh.
    for worker in _pool.workers:
        worker.process.stdin.close()
        worker.process.stdout.close()
    _pool = _Pool()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)
atexit.register(lambda: _pool.close())


def run(command, *, input, cwd, env, timeout, limit):
    # Oversized inputs retain the one-shot CLI's existing parsing/size contract.
    if not _SUPPORTS_PIPES or len(input) > 4096:
        return subprocess.run(command, input=input, capture_output=True, text=True,
                              timeout=timeout, cwd=cwd, env=env)
    return _pool.run(command, input, cwd, env, timeout, limit)
