"""Gives every biller call a deadline (brief 2.6: 10 seconds)."""
import threading
from concurrent.futures import Future


class TimeoutGateway:
    def __init__(self, gateway, seconds: float = 10.0):
        self.gateway, self.seconds = gateway, seconds

    def inquire(self, service, fields):
        return self._call(self.gateway.inquire, service, fields)

    def pay(self, service, payment):
        return self._call(self.gateway.pay, service, payment)

    def query(self, service, payment):
        return self._call(self.gateway.query, service, payment)

    def _call(self, function, *args):
        # One thread per call, so a slow biller cannot queue up the others.
        result = Future()

        def run():
            try:
                result.set_result(function(*args))
            except BaseException as error:
                result.set_exception(error)

        threading.Thread(target=run, daemon=True).start()
        return result.result(timeout=self.seconds)  # raises TimeoutError
