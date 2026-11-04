import unittest

from admin_app.state import bind_state, create_initial_state
from admin_app.tools import (
    book_calendar_meeting,
    evaluate_visa_and_travel_policy,
    find_optimal_meeting_slots,
    generate_daily_briefing,
    prepare_travel_itinerary,
    search_steerco_documents,
    send_calendar_email_invite,
    share_steerco_documents,
)


class AgentToolTests(unittest.TestCase):
    def setUp(self):
        self.state = create_initial_state()

    def test_travel_itinerary_records_destination_contact_drafts(self):
        with bind_state(self.state):
            itinerary = prepare_travel_itinerary(
                "Priya Sharma",
                "London",
                "2026-11-09",
                "2026-11-12",
                "People Ops Summit",
            )

        self.assertEqual(itinerary["country"], "United Kingdom")
        self.assertEqual(len(itinerary["coordination_requests"]), 2)
        self.assertEqual(itinerary["status"], "DRAFT_READY_FOR_REVIEW")
        self.assertEqual(len(self.state["sent_emails"]), 1)
        self.assertEqual(self.state["sent_emails"][0]["category"], "TRAVEL")
        self.assertEqual(self.state["sent_emails"][0]["to"], ["priya@company.com"])

    def test_travel_policy_checks_citizenship_and_budget(self):
        with bind_state(self.state):
            result = evaluate_visa_and_travel_policy(
                "Priya Sharma", "United Kingdom", "Summit", "2026-11-09", 3000
            )
            no_estimate = evaluate_visa_and_travel_policy(
                "Priya Sharma", "London office, United Kingdom", "Summit", "2026-11-09"
            )

        self.assertEqual(result["visa_type_required"], "UK Standard Visitor (Business) Visa")
        self.assertEqual(result["policy_verdict"], "OVER_CAP_REQUIRES_VP_OVERRIDE")
        self.assertEqual(no_estimate["policy_verdict"], "COST_ESTIMATE_REQUIRED")

    def test_meeting_agent_can_find_book_and_invite_attendees(self):
        with bind_state(self.state):
            slots = find_optimal_meeting_slots(["Alice", "Bob"], "2026-11-02", 30)
            meeting = book_calendar_meeting(
                "Operations sync",
                slots["matching_slots"][0]["start_time_utc"],
                30,
                ["alice@company.com", "bob@company.com"],
                "Align on current operations priorities.",
            )
            invite = send_calendar_email_invite(
                meeting["attendees"],
                meeting["title"],
                meeting["start_time_utc"],
                "Alice and Bob: 10:00 AM local",
                meeting["meeting_link"],
                meeting["agenda"],
            )

        self.assertEqual(meeting["status"], "CONFIRMED")
        self.assertEqual(invite["status"], "SENT")
        self.assertEqual(len(self.state["sent_emails"]), 1)
        self.assertEqual(self.state["sent_emails"][0]["category"], "MEETING")
        self.assertIn("Alice and Bob", self.state["sent_emails"][0]["body"])

    def test_seeded_calendar_blocks_are_visible_and_timezone_aware_slots_avoid_them(self):
        with bind_state(self.state):
            slots = find_optimal_meeting_slots(
                ["all employees"], "2026-11-02", 30
            )

        self.assertEqual(len(self.state["calendar_events"]), 5)
        self.assertEqual(slots["matching_slots"][0]["start_time_utc"], "2026-11-02T13:00:00Z")
        self.assertEqual(
            slots["matching_slots"][0]["local_times"]["Alice Carter"],
            "08:00 AM - 08:30 AM (America/New_York)",
        )
        self.assertEqual(
            slots["matching_slots"][0]["local_times"]["Priya Sharma"],
            "06:30 PM - 07:00 PM (Asia/Kolkata)",
        )

    def test_meeting_search_skips_a_prescheduled_calendar_block(self):
        with bind_state(self.state):
            slots = find_optimal_meeting_slots(["Bob"], "2026-11-02", 90)

        self.assertEqual(slots["matching_slots"][0]["start_time_utc"], "2026-11-02T11:30:00Z")

    def test_document_search_returns_latest_version_and_share_resolves_stale_id(self):
        with bind_state(self.state):
            search = search_steerco_documents("latest global strategy AI roadmap")
            shared = share_steerco_documents(["STEERCO-STRATEGY-2026-10-25"], "Alice Carter")

        self.assertEqual(len(search["documents"]), 1)
        self.assertEqual(search["documents"][0]["version"], "v4.2")
        self.assertEqual(shared["documents"][0]["document_id"], "STEERCO-STRATEGY-2026-11-01")

    def test_daily_briefing_includes_all_attention_sections(self):
        self.state["calendar_events"].append({
            "event_id": "EVT-1001",
            "title": "SteerCo check-in",
            "start_time_utc": "2026-11-02T15:00:00Z",
            "attendees": ["alice@company.com"],
        })
        self.state["calendar_events"].append({
            "event_id": "EVT-1002",
            "title": "People Ops check-in",
            "start_time_utc": "2026-11-02T16:00:00Z",
            "attendees": ["priya@company.com"],
        })
        with bind_state(self.state):
            briefing = generate_daily_briefing("2026-11-02")

        self.assertIn("SteerCo check-in", {event["title"] for event in briefing["schedule"]})
        self.assertEqual(len(briefing["schedule"]), 3)
        self.assertTrue(briefing["important_emails"])
        self.assertTrue(briefing["pending_tasks"])
        self.assertTrue(briefing["missed_follow_ups"])
        self.assertTrue(briefing["action_items"])
        self.assertIn("OVERDUE", {item["timeliness"] for item in briefing["action_items"]})
        self.assertEqual(self.state["latest_briefing"]["briefing_id"], "BRF-701")


if __name__ == "__main__":
    unittest.main()
