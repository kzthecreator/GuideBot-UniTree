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
        self.recoveries=0
        self.recovery_first=None
        self.recovery_last=None
        self.recovery_samples=0
        self.last_rejection=None

    def recover(self, source, receipt):
        # Never increase the offset: a delayed backlog must remain old.
        candidate=min(self.offset,receipt-source-self.margin)
        permitted=.05+.001*max(0.,receipt-self.first_receipt)
        valid=(self.initial_offset-candidate<=permitted and
               0<=receipt-(source+candidate)<=self.max_age)
        if self.recovery_last is not None:
            previous_source,previous_receipt=self.recovery_last
            valid=valid and source>previous_source and receipt>previous_receipt and abs(
                (source-previous_source)-(receipt-previous_receipt))<=.1
        self.recovery_last=(source,receipt)
        if not valid:
            self.recovery_first=None;self.recovery_samples=0
            return
        if self.recovery_first is None:self.recovery_first=receipt
        self.recovery_samples+=1
        if self.recovery_samples>=25 and receipt-self.recovery_first>=self.warmup:
            self.offset=candidate
            self.last_source,self.last_receipt=source,receipt
            self.fault=None;self.recoveries+=1
            self.recovery_first=None;self.recovery_last=None;self.recovery_samples=0

    def observe(self, source, receipt):
        if not all(math.isfinite(v) for v in (source,receipt)) or source<=0:
            return
        if self.fault:
            self.recover(source,receipt)
            return
        if self.last_source is not None and source<=self.last_source:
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
        self.last_rejection=None
        if self.fault or self.offset is None or source<=0 or not all(math.isfinite(v) for v in (source,receipt)):
            self.last_rejection=self.fault or ('warming_up' if self.offset is None else 'invalid_stamp')
            return None
        corrected=source+self.offset
        age=receipt-corrected
        if age<0:self.last_rejection='future_stamp'
        elif age>self.max_age:self.last_rejection='stale_stamp'
        return corrected if 0<=age<=self.max_age else None
