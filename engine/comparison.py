import re

from engine.status import Milestone, get_milestone, is_backward_move
from store.interface import EventLogStore, PermitRecord, Upload


def canonical_uploads(store: EventLogStore) -> list[Upload]:
    """One version per report date: the last uploaded revision wins."""
    by_date: dict[str, Upload] = {}
    for upload in store.get_upload_history():
        existing = by_date.get(upload.report_date)
        if existing is None or (upload.id or 0) > (existing.id or 0):
            by_date[upload.report_date] = upload
    return sorted(by_date.values(), key=lambda u: u.report_date)


def select_upload(uploads: list[Upload], report_date: str | None) -> Upload | None:
    if report_date is None:
        return uploads[-1] if uploads else None
    return next((u for u in uploads if u.report_date == report_date), None)


def is_closed(status: str) -> bool:
    return get_milestone(status) == Milestone.CLOSED


_RECORD_NUMBER = re.compile(r'^([A-Z]+-[A-Z]+)-(\d{2})-(\d+)$')
_EARLY_STAGES = (Milestone.APPLICATION_REVIEW, Milestone.PENDING_NO_ISSUES)


def is_draft(record_number: str) -> bool:
    """Accela gives unsubmitted applications a temporary number like 26TMP-092348."""
    return 'TMP' in record_number.upper()


def _record_order(record_number: str) -> tuple[str, tuple[int, int]] | None:
    match = _RECORD_NUMBER.match(record_number.strip().upper())
    return (match[1], (int(match[2]), int(match[3]))) if match else None


class ReportRange:
    """The span of permit numbers a report covers.

    The county numbers permits in the order they are submitted, so a permit that
    is missing from the older report but has an older number was not submitted
    since then: the two exports were searched or filtered differently.
    """

    def __init__(self, permits: list[PermitRecord]):
        self.spans: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {}
        for p in permits:
            parsed = _record_order(p.record_number)
            if parsed:
                prefix, order = parsed
                low, high = self.spans.get(prefix, (order, order))
                self.spans[prefix] = (min(low, order), max(high, order))

    def submitted_since(self, permit: PermitRecord) -> bool:
        parsed = _record_order(permit.record_number)
        if not parsed or parsed[0] not in self.spans:
            return True
        low, high = self.spans[parsed[0]]
        if parsed[1] > high:
            return True
        # Within the range, still surface applications under review: hiding a
        # real one is worse than showing one the last export left out.
        return parsed[1] >= low and get_milestone(permit.current_status) in _EARLY_STAGES


def report_check(from_permits: list[PermitRecord], to_permits: list[PermitRecord]) -> dict:
    """Count homes that only one of the two reports includes, so gaps are visible."""
    before = {p.record_number for p in from_permits}
    after = {p.record_number for p in to_permits}
    covered = ReportRange(from_permits)
    return {
        'only_in_newer': sum(
            1 for p in to_permits
            if p.record_number not in before and not is_draft(p.record_number) and not covered.submitted_since(p)
        ),
        'only_in_older': sum(1 for rn in before - after if not is_draft(rn)),
    }


def already_closed_new_to_report(from_permits: list[PermitRecord], to_permits: list[PermitRecord]) -> list[dict]:
    """Records closed in the newer report that the older report did not include.

    These are not counted as changes; they are listed so the user can see why
    the newer report has more closed homes than the comparison shows.
    """
    previous = {p.record_number for p in from_permits}
    return [
        {'record_number': p.record_number, 'address': p.address, 'status': p.current_status}
        for p in sorted(to_permits, key=lambda permit: permit.record_number)
        if p.record_number not in previous and is_closed(p.current_status)
    ]


def snapshot_transitions(from_permits: list[PermitRecord], to_permits: list[PermitRecord], from_date: str) -> list[dict]:
    previous = {p.record_number: p for p in from_permits}
    covered = ReportRange(from_permits)
    transitions = []
    for p in sorted(to_permits, key=lambda permit: permit.record_number):
        if is_draft(p.record_number):
            continue
        prior = previous.get(p.record_number)
        if prior is not None and prior.current_status != p.current_status:
            transitions.append({
                'record_number': p.record_number, 'address': p.address,
                'from_status': prior.current_status, 'to_status': p.current_status,
                'is_new': False,
                'is_backward': is_backward_move(get_milestone(prior.current_status), get_milestone(p.current_status)),
                'is_tracked_milestone': prior.current_milestone != p.current_milestone,
            })
        elif prior is None and p.first_seen_date > from_date:
            # Export omissions must not relabel already-known records as new.
            if is_closed(p.current_status):
                # A home only counts as closed when the previous report showed it
                # open. A closed record missing from the previous report usually
                # comes from a wider date range or different filters, not a closing.
                continue
            if not covered.submitted_since(p):
                continue
            transitions.append({
                'record_number': p.record_number, 'address': p.address,
                'from_status': 'New Application', 'to_status': p.current_status,
                'is_new': True, 'is_backward': False, 'is_tracked_milestone': True,
            })
    return transitions


def compare_reports(store: EventLogStore, from_date: str, to_date: str) -> dict:
    uploads = canonical_uploads(store)
    from_upload = select_upload(uploads, from_date)
    to_upload = select_upload(uploads, to_date)
    if not from_upload or not to_upload:
        return {'error': 'One or both reports not found'}
    if from_date > to_date:
        return {'error': 'From report must not be later than to report'}
    from_permits = store.get_snapshot(from_upload.id)
    to_permits = store.get_snapshot(to_upload.id)
    transitions = snapshot_transitions(from_permits, to_permits, from_date)
    return {
        'from_report': {'id': from_upload.id, 'date': from_date, 'filename': from_upload.filename},
        'to_report': {'id': to_upload.id, 'date': to_date, 'filename': to_upload.filename},
        'transitions': transitions,
        'already_closed_new_to_report': already_closed_new_to_report(from_permits, to_permits),
        'report_check': report_check(from_permits, to_permits),
    }
