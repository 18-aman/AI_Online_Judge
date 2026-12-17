"""Process-local build reuse and weighted container admission."""
from collections import OrderedDict, deque
from contextlib import contextmanager
import hashlib
import json
import os
import stat
from threading import Condition, Lock
from time import monotonic


class MemoryBudget:
    def __init__(self, capacity):
        self.available = self.capacity = capacity
        self.waiters = deque()
        self.cv = Condition()

    @contextmanager
    def reserve(self, mb):
        # A large job may run alone. FIFO avoids starving it behind smaller jobs.
        need = min(mb, self.capacity)
        ticket = object()
        with self.cv:
            self.waiters.append(ticket)
            self.cv.wait_for(lambda: self.waiters[0] is ticket and self.available >= need)
            self.waiters.popleft()
            self.available -= need
            self.cv.notify_all()
        try:
            yield
        finally:
            with self.cv:
                self.available += need
                self.cv.notify_all()


class BuildCache:
    def __init__(self, capacity, ttl=900):
        self.capacity = capacity
        self.ttl = ttl
        self.entries = OrderedDict()
        self.size = 0
        self.lock = Lock()
        self.stripes = [Lock() for _ in range(128)]

    @staticmethod
    def key(owner, image, runtime, source):
        context = json.dumps([owner, image, runtime, source], sort_keys=True)
        return hashlib.sha256(context.encode()).digest()

    def guard(self, key):
        return self.stripes[key[0] % len(self.stripes)]

    def restore(self, key, path):
        with self.lock:
            item = self.entries.get(key)
            if item is None:
                return False
            expires, size, files = item
            if monotonic() >= expires:
                self.size -= size
                del self.entries[key]
                return False
            self.entries.move_to_end(key)
        for name, data, executable in files:
            target = path / name
            target.write_bytes(data)
            target.chmod(0o755 if executable else 0o644)
        return True

    def save(self, key, path, runtime):
        # The build container has exited. Never follow links or persist arbitrary
        # compiler outputs. Unknown layouts still run, but bypass the cache.
        files = []
        size = 0
        artifact = runtime["artifact"]
        for target in path.iterdir():
            if target.name == runtime["file"]:
                continue
            if not artifact or not target.match(artifact) or len(files) >= 128:
                return
            info = target.lstat()
            size += info.st_size
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                    size > min(self.capacity, 16 * 1024**2)):
                return
            files.append((target.name, target.read_bytes(), bool(info.st_mode & 0o111)))
        if artifact and not files:
            return
        with self.lock:
            if key in self.entries:
                self.size -= self.entries.pop(key)[1]
            while self.entries and (self.size + size > self.capacity or len(self.entries) >= 128):
                self.size -= self.entries.popitem(last=False)[1][1]
            self.entries[key] = (monotonic() + self.ttl, size, files)
            self.size += size


budget = MemoryBudget(max(2048, int(os.getenv("JUDGE_MEMORY_MB", "2048"))))
builds = BuildCache(max(0, int(os.getenv("JUDGE_CACHE_MB", "64"))) * 1024**2)
