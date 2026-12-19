"""Shared media request budget and per-transfer throughput feedback."""
import threading
from contextlib import contextmanager

MAX_THREADS=8
START_THREADS=4

class Budget:
    def __init__(self):
        self.slots=threading.BoundedSemaphore(MAX_THREADS)
        self.lock=threading.Lock()
        self.jobs=[]

    def divide(self):
        if not self.jobs:return
        share,extra=divmod(MAX_THREADS,len(self.jobs))
        for i,job in enumerate(self.jobs):
            job.ceiling=max(1,min(job.workers,share+int(i<extra)))

    @contextmanager
    def sharing(self,job):
        with self.lock:
            self.jobs.append(job)
            self.divide()
        try:yield
        finally:
            with self.lock:
                self.jobs.remove(job)
                self.divide()

class Flow:
    """Take a fresh baseline after a pause, a retry or a change in available slots."""
    def __init__(self):
        self.reset()

    def reset(self,cooldown=0):
        self.cap=None
        self.sample=None
        self.trial=None
        self.rate=0
        self.cooldown=cooldown
        self.slow=0

    def observe(self,now,count,size,limit,cap):
        if cap!=self.cap:
            if self.cap is not None:self.reset()
            self.cap=cap
            self.sample=(now,count,size)
            return min(limit,cap)
        then,parts,used=self.sample
        elapsed=now-then
        # Very short windows are dominated by connection setup and packet bursts.
        if elapsed<5 or count-parts<max(3,limit) and (elapsed<15 or count-parts<2):
            return limit
        speed=(size-used)/elapsed
        self.sample=(now,count,size)
        if self.trial:
            before,baseline=self.trial
            self.trial=None
            if speed<baseline*1.08:
                self.rate=baseline
                self.cooldown=3
                return before
            self.rate=speed
            self.cooldown=1
            return limit
        if self.rate and speed<self.rate*.70:
            self.slow+=1
            if self.slow>=2:
                self.reset(2)
                return max(1,limit-1)
            return limit
        self.slow=0
        self.rate=(self.rate+speed)/2 if self.rate else speed
        if self.cooldown:
            self.cooldown-=1
        elif limit<cap:
            self.trial=(limit,self.rate)
            return limit+1
        return limit

