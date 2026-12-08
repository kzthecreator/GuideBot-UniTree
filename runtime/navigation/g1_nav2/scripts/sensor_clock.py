"""Source clock translation with bounded downward drift correction, never refreshing old data."""
import math


class FixedSensorClock:
    def __init__(self, warmup=1., margin=.01, max_age=.5):
        self.warmup,self.margin,self.max_age=warmup,margin,max_age
        self.first_receipt=None
        self.last_source=None
        self.minimum_delay=None
        self.samples=0
        self.offset=None
        self.last_receipt=None
        self.fault=None
        self.initial_offset=None

    def observe(self, source, receipt):
        if not all(math.isfinite(v) for v in (source,receipt)) or source<=0:
            return
        if self.last_source is not None and source<=self.last_source:
            return
        if self.fault:
            return
        if self.offset is not None:
            # A large source/host discontinuity is not oscillator drift.
            delta=(source-self.last_source)-(receipt-self.last_receipt)
            if delta>.1:
                self.fault='clock_discontinuity'
                return
            candidate=receipt-source-self.margin
            if candidate<self.offset:
                if self.initial_offset-candidate>.05+.001*(receipt-self.first_receipt):
                    self.fault='clock_drift_exceeded'
                    return
                # Only move timestamps into the past. Delayed data can never
                # increase the offset or acquire a new receipt-time stamp.
                self.offset=candidate
            self.last_source,self.last_receipt=source,receipt
            return
        if self.first_receipt is None:
            self.first_receipt=receipt
        self.last_source=source
        self.last_receipt=receipt
        difference=receipt-source
        self.minimum_delay=difference if self.minimum_delay is None else min(self.minimum_delay,difference)
        self.samples+=1
        if self.samples>=25 and receipt-self.first_receipt>=self.warmup:
            # Lowest observed transport delay plus a small past-time margin.
            self.offset=self.minimum_delay-self.margin
            self.initial_offset=self.offset

    def correct(self, source, receipt):
        if self.fault or self.offset is None or source<=0 or not all(math.isfinite(v) for v in (source,receipt)):
            return None
        corrected=source+self.offset
        age=receipt-corrected
        return corrected if 0<=age<=self.max_age else None
