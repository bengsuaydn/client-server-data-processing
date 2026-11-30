"""Thread-safe in-memory job records and allowed status transitions."""

import logging
import threading
import uuid

from server.validation import OPERATIONS


class JobRegistry:
    def __init__(self, on_change=None):
        self._jobs = {}
        self._uploads_in_progress = set()
        self._lock = threading.Lock() # Yeni bir kilit nesnesi oluşturuyor.
        self._on_change = on_change

    def set_on_change(self, callback):
        # Specifies the callback function to be called when job changes occur.
        with self._lock:
            self._on_change = callback

    def _notify(self, event_type, record):
        # It's notifying the WebSocket panel.
        callback = self._on_change
        if callback is not None:
            try:
                callback(event_type, record)
            except Exception:
                logging.exception("job event observer failed")

    def create_job(self, operation, filename):
        # It creates and saves a new job.
        if operation not in OPERATIONS:
            raise ValueError("unsupported operation")
        job_id = uuid.uuid4().hex
        record = {
            "job_id": job_id,
            "operation": operation,
            "filename": filename,
            "status": "WAITING_FOR_UPLOAD",
            "result": None,
            "report_filename": None,
            "error": None,
        }
        with self._lock:
            self._jobs[job_id] = record
        self._notify("job_created", record)
        return record

    def get_job(self, job_id):
        # It retrieves a single job per ID.
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self):
        with self._lock:
            return list(self._jobs.values())

    def begin_upload(self, job_id):
        """It doesn't upload the file.
        It separates the job before starting the upload,
        thus preventing the same file from being uploaded
        simultaneously over two connections."""
        with self._lock:
            record = self._jobs.get(job_id)
            if (record is None or record["status"] != "WAITING_FOR_UPLOAD"
                    or job_id in self._uploads_in_progress):
                return None
            self._uploads_in_progress.add(job_id)
            return record

    def finish_upload(self, job_id):
        # It completes the file upload and sets the status to READY.
        with self._lock:
            record = self._jobs.get(job_id)
            self._uploads_in_progress.discard(job_id)
            if record is None or record["status"] != "WAITING_FOR_UPLOAD":
                return False
            record["status"] = "READY"
        self._notify("job_updated", record)
        return True

    def cancel_upload(self, job_id):
        # It removes the temporary installation lock if the installation fails.
        with self._lock:
            self._uploads_in_progress.discard(job_id)

    def start_job(self, job_id):
        # It only starts a job that is in the READY state.
        # Therefore, the job cannot be run again.
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None or record["status"] != "READY":
                return None
            record["status"] = "PROCESSING"
        self._notify("job_updated", record)
        return record


    def complete_job(self, job_id, result, report_filename):
        """
        When the worker returns a success or failure response,
        either `complete_job()` or `fail_job()` terminates the process.
        """
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None or record["status"] != "PROCESSING":
                return False
            record.update(status="COMPLETED", result=result,
                          report_filename=report_filename, error=None)
        self._notify("job_updated", record)
        return True

    def fail_job(self, job_id, error):
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None or record["status"] != "PROCESSING":
                return False
            record.update(status="FAILED", error=error)
        self._notify("job_updated", record)
        return True



## with self._lock: demek "kilidi al ve bu kod bloğu boyunca kilidi elinde tut"
## with self._lock: → Kilidi al.
##Kod bloğunun bitmesi → Kilidi bırak.

## Peki neden kilitliyoruz?
##Çünkü başka bir thread de aynı anda self._jobs sözlüğüne kayıt ekliyor veya
# mevcut kayıtları değiştiriyor olabilir.
