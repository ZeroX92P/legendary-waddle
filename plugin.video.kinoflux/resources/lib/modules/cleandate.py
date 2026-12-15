# -*- coding: utf-8 -*-

"""
KinoFlux — ISO-8601 Date to UTC Epoch Conversion
"""

import datetime
import re

_ISO_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)


def iso_2_utc(iso_ts):
    if not iso_ts:
        return 0
    s = str(iso_ts).strip()
    m = _ISO_RE.match(s)
    if not m:
        return 0

    year, month, day, hour, minute, second = (int(x) for x in m.groups()[:6])
    tz_part = m.group(7)

    try:
        d = datetime.datetime(year, month, day, hour, minute, second)
    except ValueError:
        return 0

    dif = datetime.timedelta()
    if tz_part and tz_part != "Z":
        sign = tz_part[0]
        tz_digits = tz_part[1:].replace(":", "")
        hours = int(tz_digits[:2])
        minutes = int(tz_digits[2:4]) if len(tz_digits) >= 4 else 0
        if sign == "-":
            hours = -hours
            minutes = -minutes
        dif = datetime.timedelta(hours=hours, minutes=minutes)

    utc_dt = (d - dif).replace(tzinfo=datetime.timezone.utc)
    return utc_dt.timestamp()
