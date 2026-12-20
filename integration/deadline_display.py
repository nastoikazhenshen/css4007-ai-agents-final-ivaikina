"""Display-only deadline projection for TenderScout candidate inventory.

A source-native wall-clock time is NOT a canonical procurement deadline, and
recent source-window verification is NOT exhaustive amendment/current proof.
This module never writes TenderRecord facts or changes Active/History routing.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

_STAMP=re.compile(r'^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?$')


def source_deadline_parts(raw_value):
    """Preserve local clock and offset; never assign an IANA timezone."""
    if not isinstance(raw_value,str):
        return None
    value=raw_value.strip()
    if not _STAMP.fullmatch(value):
        return None
    try:
        if 'T' not in value:
            return {'date':date.fromisoformat(value).isoformat(),'time':None,
                    'timezone':None,'timezone_type':'unspecified'}
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        offset=dt.utcoffset()
        if offset is None:
            zone=None
        else:
            secs=int(offset.total_seconds())
            sign='+' if secs>=0 else '-'
            zone=f'UTC{sign}{abs(secs)//3600:02d}:{abs(secs)%3600//60:02d}'
        return {'date':dt.date().isoformat(),'time':dt.strftime('%H:%M'),
                'timezone':zone,'timezone_type':'fixed_offset' if zone else 'unspecified'}
    except (ValueError,TypeError):
        return None


def _document_deadline(schedule):
    if not isinstance(schedule, dict) or schedule.get('conflicting'):
        return None
    candidate = schedule.get('candidate')
    if not isinstance(candidate, dict) or candidate.get('date_type') not in ('submission', 'extended_submission'):
        return None
    parts = source_deadline_parts(candidate.get('deadline_date_proposed'))
    if not parts or parts['time'] or not candidate.get('original_excerpt'):
        return None
    clock = candidate.get('deadline_time_proposed')
    zone = candidate.get('timezone_proposed')
    try:
        ZoneInfo(zone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        zone = None
    if not isinstance(clock, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', clock):
        clock = None
    return {**parts, 'time': clock, 'timezone': zone, 'timezone_type': 'iana' if zone else 'unspecified'}


def _elapsed(day, clock, zone, now):
    if not day:
        return False
    try:
        deadline_day = date.fromisoformat(day)
        if zone and zone.startswith('UTC') and zone != 'UTC':
            tz = datetime.fromisoformat('2000-01-01T00:00:00' + zone[3:]).tzinfo
        else:
            tz = ZoneInfo(zone) if zone else timezone.utc
        local = now.astimezone(tz)
        if zone and clock:
            return local >= datetime.fromisoformat(day + 'T' + clock).replace(tzinfo=tz)
        # Compare calendar dates when the official zone or clock is absent.
        return local.date() > deadline_day
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return False


def deadline_display_fields(item, raw, temporal, *, schedule=None, now=None):
    """Project observed dates into the inventory without changing routing."""
    source = source_deadline_parts((raw or {}).get('deadline_text'))
    canonical = item.get('bid_deadline')
    verified = bool((temporal or {}).get('deadline_current_verified')) and bool(canonical)
    document = _document_deadline(schedule)
    if document and not verified:
        origin = 'document'
        parts = document
    elif canonical:
        origin = 'canonical'
        zone = item.get('deadline_timezone')
        parts = {'date': canonical, 'time': item.get('bid_deadline_time'),
                 'timezone': zone, 'timezone_type': 'iana' if zone else 'unspecified'}
    elif source:
        origin = 'source_native'
        parts = source
    else:
        origin = 'missing'
        parts = {'date': None, 'time': None, 'timezone': None, 'timezone_type': 'unspecified'}

    return {
        **{'deadline_display_' + k: v for k, v in parts.items()},
        'deadline_display_origin': origin,
        'deadline_display_current_verified': verified,
        'deadline_display_elapsed': _elapsed(parts['date'], parts['time'], parts['timezone'],
                                             now or datetime.now(timezone.utc)),
        'deadline_display_status': ('current_verified' if verified
            else 'document_date_current_unverified' if origin == 'document'
            else 'source_date_amendments_unverified' if origin == 'source_native'
            else 'canonical_date_current_unverified' if origin == 'canonical'
            else 'date_missing'),
    }
