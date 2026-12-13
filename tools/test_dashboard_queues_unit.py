import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import dashboard_queues as q

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def age(posted, now):
    if not posted:
        return None
    try:
        dt = datetime.fromisoformat(str(posted).replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt > now + timedelta(days=1):
            return None
        return max(0, (now.date() - dt.astimezone(now.tzinfo).date()).days)
    except (TypeError, ValueError):
        return None


def location(job):
    value = str(job.get('location') or '')
    if value.startswith('Exclude:') or value.startswith('Hold:'):
        return value
    return 'Michigan: Metro Lansing'


def classify(**overrides):
    job = {
        'application_status': 'Interested', 'is_active': 1,
        'decision': 'strong_match', 'salary_status': 'pass',
        'posted_date': '2026-11-25', 'gaps': '[]',
        'location': 'Lansing, MI',
    }
    job.update(overrides)
    return q.classify_job(job, NOW, age, location)


class DashboardQueueUnitTests(unittest.TestCase):
    def test_primary_partition_has_eight_unique_keys(self):
        self.assertEqual(len(q.PARTITION_KEYS), 8)
        self.assertEqual(len(set(q.PARTITION_KEYS)), 8)

    def test_overlay_queues_are_not_primary_partition_members(self):
        self.assertEqual(q.ALL_QUEUE_KEYS[-2:], ('saved', 'all'))
        self.assertFalse(set(q.OVERLAY_QUEUES) & set(q.PARTITION_QUEUES))

    def test_fresh_qualified_role_is_actionable(self):
        self.assertEqual(classify()['queue'], 'actionable')

    def test_application_stage_precedes_every_other_state(self):
        self.assertEqual(classify(application_status='Offer', is_active=0,
                                  decision='reject')['queue'], 'tracked')

    def test_inactive_precedes_rejection(self):
        self.assertEqual(classify(is_active=0, decision='reject')['queue'], 'inactive')

    def test_salary_rejection_and_qualification_rejection_are_rejected(self):
        self.assertEqual(classify(salary_status='reject')['queue'], 'rejected')
        self.assertEqual(classify(decision='reject')['queue'], 'rejected')

    def test_missing_or_unparseable_dates_fail_closed(self):
        for value in (None, '', 'nonsense'):
            with self.subTest(value=value):
                self.assertEqual(classify(posted_date=value)['queue'], 'unverified')

    def test_production_calendar_age_helper_rejects_far_future_dates(self):
        self.assertIsNone(q.calendar_age_days(NOW + timedelta(days=2), NOW))
        self.assertEqual(q.calendar_age_days(NOW + timedelta(hours=12), NOW), 0)

    def test_future_date_is_not_actionable_and_is_unverified(self):
        self.assertEqual(classify(posted_date='2026-12-05')['queue'], 'unverified')

    def test_45_day_boundary_is_inclusive(self):
        self.assertEqual(classify(posted_date='2026-10-16')['queue'], 'actionable')
        self.assertEqual(classify(posted_date='2026-10-15')['queue'], 'stale')

    def test_staleness_precedes_salary_verification(self):
        self.assertEqual(classify(posted_date='2026-08-01',
                                  salary_status='verify')['queue'], 'stale')

    def test_salary_unknown_and_overlap_require_verification(self):
        self.assertEqual(classify(salary_status='verify')['queue'], 'salary')
        result = classify(salary_status='overlap')
        self.assertEqual(result['queue'], 'salary')
        self.assertIn('$70,000', result['reason'])

    def test_unknown_salary_vocabulary_fails_closed(self):
        self.assertEqual(classify(salary_status='ok')['queue'], 'review')
        self.assertEqual(classify(salary_status=None)['queue'], 'review')

    def test_location_exclusion_and_hold_are_distinct(self):
        self.assertEqual(classify(location='Exclude: outside target geography')['queue'], 'rejected')
        self.assertEqual(classify(location='Hold: confirm U.S. eligibility')['queue'], 'review')

    def test_unknown_decision_fails_closed(self):
        self.assertEqual(classify(decision=None)['queue'], 'review')
        self.assertEqual(classify(decision='new_unrecognized_value')['queue'], 'review')

    def test_gap_reason_is_exposed_for_rejected_and_review(self):
        rejected = classify(decision='reject', gaps=json.dumps(['Missing HR experience']))
        reviewed = classify(decision='review', gaps=json.dumps(['Needs credential review']))
        self.assertIn('Missing HR experience', rejected['reason'])
        self.assertIn('Needs credential review', reviewed['reason'])

    def test_malformed_gap_json_does_not_crash(self):
        self.assertEqual(classify(decision='review', gaps='{broken')['queue'], 'review')

    def test_board_presence_never_claims_open_application(self):
        text = q.board_presence_label({'discovery_platform': 'workday',
                                       'last_seen_at': '2026-11-30T10:00:00'})
        self.assertIn('does not confirm', text)
        self.assertNotIn('currently accepting', text.lower())

    def test_missing_board_scan_is_explicitly_unverified(self):
        text = q.board_presence_label({'discovery_platform': 'workday'})
        self.assertIn('unverified', text.lower())

    def test_queue_stage_reconciliation(self):
        self.assertEqual(q.reconcile_queue_with_stage('actionable', 'Applied'), 'tracked')
        self.assertEqual(q.reconcile_queue_with_stage('tracked', 'Interested'), 'all')
        self.assertEqual(q.reconcile_queue_with_stage('saved', 'Offer'), 'saved')
        self.assertEqual(q.reconcile_queue_with_stage(None, 'Applied'), None)


if __name__ == '__main__':
    unittest.main(verbosity=2)
