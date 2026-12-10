"""One timestamp worker per competition, with isolated stage-local response IDs."""
from pathlib import Path
import threading
import os
import uuid

from .timestamps import StreamingTimestamps


class ResidentTimestamps:
    def __init__(self, directory, factory=StreamingTimestamps):
        self.directory=Path(directory)
        self.factory=factory
        self.worker=None
        self.options=None
        self.ready=None
        self.active=None
        self.closed=False
        self.lock=threading.RLock()

    def lease(self, template, callback):
        return TimestampLease(self, template, callback)

    def status(self):
        process=getattr(self.worker,'process',None)
        pid=getattr(process,'pid',None)
        result=dict(pid=pid,loaded=self.worker is not None,active=self.active is not None)
        if not isinstance(pid,int):return result
        try:
            root=Path('/proc')/str(pid)
            fields=(root/'stat').read_text().rsplit(') ',1)[1].split()
            result['cpu_seconds']=(int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK')
            for line in (root/'smaps_rollup').read_text().splitlines():
                key=line.split(':',1)[0]
                if key in {'Rss','Pss','Swap'}:result[key.lower()+'_mib']=round(int(line.split()[1])/1024,2)
        except (OSError,ValueError,IndexError):pass
        return result

    def route(self, kind, **details):
        with self.lock:
            if kind=='alignment.ready':self.ready=dict(details)
            lease=self.active
            if lease is None:return
            rid=details.get('response_id')
            if rid is not None:
                if not rid.startswith(lease.prefix):return
                details=dict(details,response_id=rid[len(lease.prefix):])
            lease.callback(kind=kind,**details)

    def attach(self, lease):
        with self.lock:
            if self.closed:raise RuntimeError('Resident timestamp worker already closed')
            if self.active is not None:raise RuntimeError('Previous timestamp stage is still active')
            template=lease.template
            options=(template.model_path,dict(template.alignment_options),dict(template.backend_options))
            if self.options is not None and options!=self.options:
                raise ValueError('Timestamp configuration changed during competition')
            lease.reused=self.worker is not None
            self.active=lease
            try:
                if self.worker is None:
                    self.options=options
                    self.directory.mkdir(parents=True,exist_ok=True)
                    self.worker=self.factory(self.directory,self.route,model_path=template.model_path,
                        alignment_options=dict(template.alignment_options),backend_options=dict(template.backend_options))
                    self.worker.start()
                else:
                    if not self.worker.enabled:raise RuntimeError('Resident timestamp worker is unavailable')
                    lease.callback(kind='alignment.ready',**dict(self.ready or {},reused=True))
            except BaseException:
                self.active=None
                if self.worker is not None and not lease.reused:self.worker.close()
                raise

    def detach(self, lease):
        with self.lock:
            if self.active is not lease:return False
            self.active=None
            for rid in lease.responses:self.worker.send('cancel',lease.prefix+rid)
            lease.responses.clear()
            return True

    def close(self):
        # Joining the reader while holding the routing lock can deadlock.
        with self.lock:
            if self.closed:return
            self.closed=True
            self.active=None
            worker=self.worker
        if worker is not None:worker.close()


class TimestampLease:
    def __init__(self, owner, template, callback):
        self.owner,self.template,self.callback=owner,template,callback
        self.alignment_options=template.alignment_options
        self.prefix=uuid.uuid4().hex+':'
        self.responses=set()
        self.reused=False
        self.closed=False

    def start(self):
        if self.closed:raise RuntimeError('Timestamp stage already closed')
        self.owner.attach(self)

    def send(self, action, response_id, payload=None):
        with self.owner.lock:
            if self.closed or self.owner.active is not self:return
            self.responses.add(response_id)
            self.owner.worker.send(action,self.prefix+response_id,payload)

    def close(self):
        if self.closed:return
        detached=self.owner.detach(self)
        self.closed=True
        if detached and self.owner.worker is not None:self.owner.worker.pause()

    def pause(self):
        if self.closed:return
        detached=self.owner.detach(self)
        if detached and self.owner.worker is not None:self.owner.worker.pause()

    def resume(self):
        if not self.closed:self.owner.attach(self)
