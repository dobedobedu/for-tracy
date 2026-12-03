"""A home counts as newly closed only when its status changes between two reports.

Regression for the 11/20 -> 12/01 comparison: the newer export started a year
earlier than the older one, so hundreds of homes that closed long ago appeared
for the first time already closed and were counted as "New Application -> Closed".
Fixtures are synthetic and reduced; they mirror the shape of that case.
"""
import csv
import io
import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault('DATABASE_URL', ':memory:')
from server import app as api
from engine.comparison import already_closed_new_to_report, snapshot_transitions
from engine.orchestrator import ingest_csv
from store.interface import PermitRecord
from store.sqlite_store import SQLiteStore


def permit(rn, status, first_seen='2026-11-20', address='1 TEST St'):
    from engine.status import get_milestone
    return PermitRecord(
        record_number=rn, record_type='Residential New Construction Permit', description='',
        address=address, city_state_zip='Sarasota, FL 34240', first_seen_date=first_seen,
        last_seen_date=first_seen, current_status=status,
        current_milestone=get_milestone(status).value,
    )


def test_open_to_closed_counts_as_newly_closed():
    before = [permit('A', 'Inspection Phase'), permit('B', 'Pending CO')]
    after = [permit('A', 'Closed - Complete', '2026-11-20'), permit('B', 'Closed - Complete', '2026-11-20')]
    moves = {(t['record_number'], t['from_status'], t['to_status']) for t in snapshot_transitions(before, after, '2026-11-20')}
    assert moves == {('A', 'Inspection Phase', 'Closed - Complete'), ('B', 'Pending CO', 'Closed - Complete')}
    assert already_closed_new_to_report(before, after) == []


def test_closed_record_missing_from_previous_report_is_not_newly_closed():
    before = [permit('A', 'Inspection Phase')]
    after = [
        permit('A', 'Inspection Phase'),
        permit('OLD-1', 'Closed - Complete', '2026-12-01'),
        permit('OLD-2', 'Closed - Withdrawn', '2026-12-01'),
    ]
    assert snapshot_transitions(before, after, '2026-11-20') == []
    listed = already_closed_new_to_report(before, after)
    assert [r['record_number'] for r in listed] == ['OLD-1', 'OLD-2']


def test_genuinely_new_open_application_still_counts_as_new():
    before = [permit('A', 'Plan Review')]
    after = [permit('A', 'Plan Review'), permit('NEW-1', 'Plan Review', '2026-12-01')]
    t = snapshot_transitions(before, after, '2026-11-20')
    assert [(x['record_number'], x['is_new'], x['from_status']) for x in t] == [('NEW-1', True, 'New Application')]


def test_closed_and_still_closed_is_not_a_change():
    before = [permit('A', 'Closed - Complete')]
    after = [permit('A', 'Closed - Complete')]
    assert snapshot_transitions(before, after, '2026-11-20') == []


def csv_bytes(rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['Date', 'Record Number', 'Record Type', 'Description', 'Project Name', 'Status'])
    for rn, address, status, date in rows:
        w.writerow([date, rn, 'Residential New Construction Permit', 'Synthetic fixture', address + ', Sarasota, FL 34240', status])
    return out.getvalue().encode()


@pytest.fixture
def client(monkeypatch):
    s = SQLiteStore(':memory:')
    s.initialize()
    # Older report: narrower date range, open permits only in this slice.
    older = [
        ('SYN-26-0001', '100 ALPHA St', 'Inspection Phase', '3/2/2025'),
        ('SYN-26-0002', '102 ALPHA St', 'Pending CO', '4/7/2025'),
        ('SYN-26-0003', '104 ALPHA St', 'Plan Review', '11/10/2026'),
    ]
    # Newer report: starts a year earlier, so long-closed homes appear for the first time.
    newer = [
        ('SYN-26-0001', '100 ALPHA St', 'Closed - Complete', '3/2/2025'),   # really closed
        ('SYN-26-0002', '102 ALPHA St', 'Pending CO', '4/7/2025'),
        ('SYN-26-0003', '104 ALPHA St', 'Plan Review', '11/10/2026'),
        ('SYN-24-0101', '200 BETA St', 'Closed - Complete', '1/2/2024'),    # old closing, new to report
        ('SYN-24-0102', '202 BETA St', 'Closed - Complete', '2/9/2024'),    # old closing, new to report
        ('SYN-24-0103', '204 BETA St', 'Closed - Withdrawn', '5/1/2024'),   # old withdrawal, new to report
        ('SYN-26-0004', '106 ALPHA St', 'Plan Review', '11/28/2026'),        # genuinely new
    ]
    ingest_csv(csv_bytes(older), 'RecordList20261120.csv', s)
    ingest_csv(csv_bytes(newer), 'RecordList20261201.csv', s)
    monkeypatch.setattr(api, 'store', s)
    with TestClient(api.app) as c:
        yield c


def test_compare_counts_only_real_closings(client):
    cmp = client.get('/api/compare?from_date=2026-11-20&to_date=2026-12-01').json()
    summary = {(x['from'], x['to']): x['count'] for x in cmp['summary']}
    assert summary == {
        ('Inspection Phase', 'Closed - Complete'): 1,
        ('New Application', 'Plan Review'): 1,
    }
    assert sorted(r['record_number'] for r in cmp['already_closed_new_to_report']) == ['SYN-24-0101', 'SYN-24-0102', 'SYN-24-0103']


def test_kanban_closed_lane_highlights_only_real_closings(client):
    board = client.get('/api/kanban?from_date=2026-11-20&report_date=2026-12-01').json()
    closed = next(c for c in board['columns'] if c['milestone'] == 'Closed')
    assert len(closed['permits']) == 4
    assert [p['record_number'] for p in closed['permits'] if p['changed']] == ['SYN-26-0001']


def test_changed_only_community_view_skips_old_closings(client):
    res = client.get('/api/communities?only_changed=true&from_date=2026-11-20&to_date=2026-12-01').json()
    shown = {p['record_number'] for c in res['communities'] for p in c['permits']}
    assert shown == {'SYN-26-0001', 'SYN-26-0004'}
