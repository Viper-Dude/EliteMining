"""Report service availability from requests already needed by searches."""

import threading

import requests


status_callback = None

_market_sources = {'Ardent': None, 'EDData': None}  # last result per source, None until asked
_market_lock = threading.Lock()


def _report(service, online, source):
    if source is None:
        status_callback(service, 'online' if online else 'offline')
        return
    # The market service is offline only when none of its sources answers. The lock keeps a
    # slower thread from publishing an outdated result last.
    with _market_lock:
        _market_sources[source] = online
        if online:
            status_callback(service, 'online')
        elif all(result is False for result in _market_sources.values()):
            status_callback(service, 'offline')


def tracked_request(service, request, *args, source=None, **kwargs):
    """source names one of the 'market' sources, which share a single status."""
    try:
        response = request(*args, **kwargs)
    except requests.exceptions.RequestException:
        if status_callback is not None:
            _report(service, False, source)
        raise
    if status_callback is not None:
        # A market source that doesn't know a system or limits us is still up
        answered = 200 <= response.status_code < 300 or (source is not None and response.status_code in (404, 429))
        _report(service, answered, source)
    return response


class ServiceWakeChecks:
    def __init__(self, after, checks):
        self._after = after
        self._checks = checks
        self._wake = None

    def suspend(self):
        self._wake = None

    def resume(self):
        wake = self._wake = object()
        failed = []
        retry_due = False

        def retry(probe, publish):
            def deliver(status):
                if self._wake is wake:
                    publish(status)

            probe(deliver)

        def first_result(probe, publish, status):
            if self._wake is not wake:
                return
            publish(status)
            if status == 'offline':
                if retry_due:
                    retry(probe, publish)
                else:
                    failed.append((probe, publish))

        def check_all():
            if self._wake is wake:
                for probe, publish in self._checks:
                    probe(lambda status, probe=probe, publish=publish:
                          first_result(probe, publish, status))

        def retry_failures():
            nonlocal retry_due
            if self._wake is wake:
                retry_due = True
                for probe, publish in failed:
                    retry(probe, publish)

        self._after(10_000, check_all)
        self._after(30_000, retry_failures)
