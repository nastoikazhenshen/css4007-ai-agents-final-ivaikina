"""Display-only deadline projection for TenderScout candidate inventory.

A source-native wall-clock time is NOT a canonical procurement deadline, and
recent source-window verification is NOT exhaustive amendment/current proof.
This module never writes TenderRecord facts or changes Active/History routing.
"""
from __future__ import annotations

from datetime import date, datetime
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


def deadline_display_fields(item, raw, temporal):
    """Explicit safe UI fields, retaining empty canonical bid_deadline."""
    raw=raw if isinstance(raw,dict) else {}
    temporal=temporal if isinstance(temporal,dict) else {}
    source=source_deadline_parts(raw.get('deadline_text'))
    canonical=item.get('bid_deadline')
    if canonical:
        origin='canonical'
        date_value=canonical
        time_value=item.get('bid_deadline_time')
        zone_value=item.get('deadline_timezone')
        zone_type='iana' if zone_value else 'unspecified'
    elif source:
        origin='source_native'
        date_value=source['date']
        time_value=source['time']
        zone_value=source['timezone']
        zone_type=source['timezone_type']
    else:
        origin='missing'
        date_value=time_value=zone_value=None
        zone_type='unspecified'

    verified=bool(temporal.get('deadline_current_verified')) and origin=='canonical'
    return {
        'deadline_display_date':date_value,
        'deadline_display_time':time_value,
        'deadline_display_timezone':zone_value,
        'deadline_display_timezone_type':zone_type,
        'deadline_display_origin':origin,
        'deadline_display_current_verified':verified,
        'deadline_display_status':('current_verified' if verified
            else 'source_date_amendments_unverified' if origin=='source_native'
            else 'canonical_date_current_unverified' if origin=='canonical'
            else 'date_missing'),
    }
