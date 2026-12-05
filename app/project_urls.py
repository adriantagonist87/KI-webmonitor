"""Canonical project detail route used by the UI and absolute mail links."""
from urllib.parse import quote
PROJECT_DETAIL_ROUTE='/projects/{pid}'
def detail_path(pid):return PROJECT_DETAIL_ROUTE.format(pid=quote(str(pid),safe=''))

NOTIFICATION_RUN_ROUTE = PROJECT_DETAIL_ROUTE + '/runs/{day}/{rid}'

def notification_run_path(pid, day, rid):
    return NOTIFICATION_RUN_ROUTE.format(pid=quote(pid, safe=''), day=day.isoformat(), rid=quote(rid, safe=''))
