"""Guards for exports that cover different homes, shared streets and draft permits.

Shapes come from the 12/01 -> 12/15 comparison; the records are synthetic.
"""
import os

import pytest

os.environ.setdefault('DATABASE_URL', ':memory:')
from engine.comparison import report_check, snapshot_transitions
from engine.parser import extract_community, resolve_community
from tests.test_closed_only_on_status_change import permit

SHARED = {'BLUE SHELL': ['Shellstone', 'Wild Blue']}
BEFORE = [permit('RES-NEW-24-000010', 'Inspection Phase'), permit('RES-NEW-26-002300', 'Plan Review')]


def new_records(after, before=BEFORE):
    return [t['record_number'] for t in snapshot_transitions(before, after, '2026-12-01') if t['is_new']]


@pytest.mark.parametrize('record,status,counts_as_new', [
    ('RES-NEW-26-002313', 'Plan Review', True),        # submitted since the last report
    ('RES-NEW-26-002313', 'Inspection Phase', True),   # submitted and already issued
    ('RES-NEW-25-000500', 'Plan Review', True),        # in range and under review: show it
    ('RES-NEW-25-000500', 'Inspection Phase', False),  # issued earlier, left out of the last export
    ('RES-NEW-23-000762', 'Inspection Phase', False),  # before the last report starts
    ('RES-NEW-23-000762', 'Plan Review', False),
])
def test_only_permits_submitted_since_the_last_report_are_new(record, status, counts_as_new):
    after = BEFORE + [permit(record, status, '2026-12-15')]
    assert new_records(after) == ([record] if counts_as_new else [])
    assert report_check(BEFORE, after)['only_in_newer'] == (0 if counts_as_new else 1)


def test_homes_missing_from_the_newer_report_are_reported():
    assert report_check(BEFORE, BEFORE[:1]) == {'only_in_newer': 0, 'only_in_older': 1}


def test_draft_is_ignored_until_it_gets_a_permit_number():
    draft = permit('26TMP-092348', '', address='8608 SANDPOINT St')
    issued = permit('RES-NEW-26-002313', 'Plan Review', '2026-12-15', '8608 SANDPOINT St')
    assert snapshot_transitions(BEFORE, BEFORE + [draft], '2026-12-01') == []
    assert new_records(BEFORE + [issued], BEFORE + [draft]) == ['RES-NEW-26-002313']
    assert report_check(BEFORE + [draft], BEFORE + [issued]) == {'only_in_newer': 0, 'only_in_older': 0}


@pytest.mark.parametrize('description,community', [
    ('CONSTRUCT NEW SFR. SS61-056.', 'Shellstone'),
    ('* Lot 1 Wild Blue', 'Wild Blue'),
    ('Lot 2 WB ***GREEN BUILDING***', 'Wild Blue'),
    ('Construction of new single family home', 'Shellstone | Wild Blue'),
    ('', 'Shellstone | Wild Blue'),
])
def test_shared_street_uses_the_community_named_in_the_description(description, community):
    assert resolve_community('852 BLUE SHELL Loop', SHARED, description) == community


@pytest.mark.parametrize('address', [
    '784 BLUE SHELL Loop', '*PP* 784 BLUE SHELL Loop', 'PP 584 BLUE SHELL Loop', '*7534 BLUE SHELL Loop',
])
def test_county_notes_before_the_house_number_do_not_hide_the_street(address):
    assert extract_community(address) == 'BLUE SHELL'


def test_unknown_street_is_one_group_regardless_of_capitals():
    assert resolve_community('1 Silverstar Ct', {}) == resolve_community('1 SILVERSTAR Ct', {})
