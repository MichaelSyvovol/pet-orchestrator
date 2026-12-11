from datetime import date


class CostWatch:
    def __init__(self, threshold, today_total, alerts, on_warn, today=date.today, on_error=None):
        self._threshold = threshold
        self._today_total = today_total
        self._alerts = alerts
        self._on_warn = on_warn
        self._today = today
        self._on_error = on_error
        self._warned_on = None
        self.last_error = None

    def check(self):
        threshold = self._threshold()
        if threshold is None:
            return False
        try:
            total = self._today_total()
        except Exception as e:
            self.last_error = type(e).__name__
            if self._on_error:
                self._on_error(str(e) or self.last_error)
            return False
        day = self._today()
        if total < threshold or self._warned_on == day:
            return False
        self._warned_on = day
        self._alerts.send_async(
            "cost", f"Today's estimated cost ${total:.2f} passed your ${threshold:.2f} warning (list-price estimate)")
        self._on_warn(total, threshold)
        return True
