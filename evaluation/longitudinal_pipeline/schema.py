from datetime import datetime
import json

CATEGORIES = "sleep personal_care eating work education household caregiving social physical_activity leisure shopping finance transportation healthcare other unknown".split()
STATUS = "occurred ongoing planned intended cancelled hypothetical unknown".split()

def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",",":"), allow_nan=False)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def timing(start=None,end=None,observed=None,day=None,bucket=None):
    issue = None
    if start and end:
        try:
            if datetime.fromisoformat(start)>=datetime.fromisoformat(end):
                issue = "nonpositive"
        except (TypeError,ValueError):
            issue = "invalid"
    precision = ("interval" if start and end else "timestamp" if start else
                 "bucket" if bucket else "date" if day else "unknown")
    return dict(start=start,end=end,observed_at=observed,day=day,bucket=bucket,
                precision=precision,issue=issue)
