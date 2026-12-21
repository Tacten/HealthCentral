# Copyright (c) 2025, Tacten and contributors

from unittest.mock import patch

import frappe
from frappe.permissions import add_user_permission
from frappe.utils import add_to_date, now_datetime

from healthcare.healthcare.bed_management.bed_event_notifications import (
	EVENT_CLEANING_ASSIGNED,
	EVENT_MAINTENANCE_ASSIGNED,
	EVENT_RESERVATION_EXPIRED,
	EVENT_TRANSFER_APPROVAL_PENDING,
	STATUS_SENT,
	STATUS_SKIPPED,
	_channel_flags,
	build_notification_content,
	deliver_bed_event,
	notify_transfer_approval_pending,
	process_expired_bed_reservations,
	resolve_recipients,
)
from healthcare.healthcare.bed_management.operational_readiness import CLEANING, MAINTENANCE, RESERVED, VACANT
from healthcare.tests.test_chart_access import NURSE, TestChartAccess
from healthcare.tests.test_ward_scope import WARD
from healthcare.tests.utils import HealthcareTestSuite


class TestBedEventNotifications(HealthcareTestSuite):
	def setUp(self):
		super().setUp()
		frappe.db.sql("delete from `tabBed Event Notification Log`")
		self._ensure_notification_settings()
		self.bed = self._inpatient_bed()

	def _ensure_notification_settings(self):
		settings = frappe.get_single("Healthcare Settings")
		if not settings.get("bed_event_notification_settings"):
			from healthcare.patches.v16_0.init_bed_event_notification_settings import execute

			execute()
		for row in settings.get("bed_event_notification_settings") or []:
			if row.event_type == EVENT_CLEANING_ASSIGNED:
				row.enable_in_app = 1
				row.enable_email = 0
		settings.save(ignore_permissions=True)

	def _inpatient_bed(self):
		company = frappe.defaults.get_defaults().company
		parent = frappe.db.get_value("Healthcare Service Unit", {"company": company, "is_group": 1}, "name")
		bed_type = frappe.db.get_value("Healthcare Service Unit Type", {"inpatient_occupancy": 1}, "name")
		doc = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit",
				"healthcare_service_unit_name": f"_Test Notif Bed {frappe.generate_hash(length=6)}",
				"company": company,
				"parent_healthcare_service_unit": parent,
				"is_group": 0,
				"service_unit_type": bed_type,
				"inpatient_occupancy": 1,
				"operational_readiness": VACANT,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications._send_in_app",
		return_value=None,
	)
	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.resolve_recipients",
		return_value=["Administrator"],
	)
	def test_deliver_bed_event_logs_success(self, _recipients, _in_app):
		deliver_bed_event(EVENT_CLEANING_ASSIGNED, {"service_unit": self.bed})
		log = frappe.get_all(
			"Bed Event Notification Log",
			filters={"event_type": EVENT_CLEANING_ASSIGNED, "delivery_status": STATUS_SENT},
			limit=1,
		)
		self.assertTrue(log)

	def test_ward_scoped_nurse_in_scope_is_recipient(self):
		TestChartAccess.make_nurse(self)
		frappe.db.delete("User Permission", {"user": NURSE})
		add_user_permission("Healthcare Service Unit", self.bed, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		recipients = resolve_recipients(EVENT_CLEANING_ASSIGNED, self.bed)
		self.assertIn(NURSE, recipients)
		frappe.db.delete("User Permission", {"user": NURSE})

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.user_may_view_service_unit",
		side_effect=lambda service_unit, user=None: user != NURSE,
	)
	def test_ward_scoped_nurse_not_in_recipients_for_out_of_scope_bed(self, _may_view):
		TestChartAccess.make_nurse(self)
		recipients = resolve_recipients(EVENT_CLEANING_ASSIGNED, WARD)
		self.assertNotIn(NURSE, recipients)
		frappe.db.delete("User Permission", {"user": NURSE})

	def test_patient_line_hidden_without_read_permission(self):
		patient = frappe.get_list("Patient", pluck="name", limit=1)[0]
		with patch.object(frappe, "has_permission", return_value=False):
			_, body = build_notification_content(
				EVENT_TRANSFER_APPROVAL_PENDING,
				{"service_unit": self.bed, "patient": patient, "reference_name": "TR-1"},
				user="Administrator",
			)
		self.assertNotIn("Patient:", body)

	def test_patient_line_shown_with_read_permission(self):
		patient = frappe.get_list("Patient", pluck="name", limit=1)[0]
		_, body = build_notification_content(
			EVENT_RESERVATION_EXPIRED,
			{"service_unit": self.bed, "patient": patient},
			user="Administrator",
		)
		self.assertIn("Patient:", body)

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications._send_in_app",
		return_value=None,
	)
	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications._send_email",
		return_value=None,
	)
	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.resolve_recipients",
		return_value=["Administrator"],
	)
	def test_email_channel_when_enabled(self, _recipients, _email, _in_app):
		settings = frappe.get_single("Healthcare Settings")
		for row in settings.bed_event_notification_settings:
			if row.event_type == EVENT_CLEANING_ASSIGNED:
				row.enable_in_app = 0
				row.enable_email = 1
		settings.save(ignore_permissions=True)

		deliver_bed_event(EVENT_CLEANING_ASSIGNED, {"service_unit": self.bed})
		self.assertTrue(
			frappe.db.exists(
				"Bed Event Notification Log",
				{"event_type": EVENT_CLEANING_ASSIGNED, "channel": "Email", "delivery_status": STATUS_SENT},
			)
		)
		for row in settings.bed_event_notification_settings:
			if row.event_type == EVENT_CLEANING_ASSIGNED:
				row.enable_in_app = 1
				row.enable_email = 0
		settings.save(ignore_permissions=True)

	def test_disabled_channels_log_skipped(self):
		settings = frappe.get_single("Healthcare Settings")
		for row in settings.bed_event_notification_settings:
			if row.event_type == EVENT_MAINTENANCE_ASSIGNED:
				row.enable_in_app = 0
				row.enable_email = 0
		settings.save(ignore_permissions=True)
		self.assertEqual((False, False), _channel_flags({"enable_in_app": 0, "enable_email": 0}))

		deliver_bed_event(EVENT_MAINTENANCE_ASSIGNED, {"service_unit": self.bed})
		self.assertTrue(
			frappe.db.exists(
				"Bed Event Notification Log",
				{"event_type": EVENT_MAINTENANCE_ASSIGNED, "delivery_status": STATUS_SKIPPED},
			)
		)
		for row in settings.bed_event_notification_settings:
			if row.event_type == EVENT_MAINTENANCE_ASSIGNED:
				row.enable_in_app = 1
				row.enable_email = 0
		settings.save(ignore_permissions=True)

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.deliver_bed_event",
		return_value=None,
	)
	def test_cleaning_transition_emits_notification(self, deliver):
		bed = frappe.get_doc("Healthcare Service Unit", self.bed)
		bed.operational_readiness = CLEANING
		bed.flags.via_operational_readiness_transition = True
		bed.save(ignore_permissions=True)
		deliver.assert_called()

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.deliver_bed_event",
		return_value=None,
	)
	def test_maintenance_transition_emits_notification(self, deliver):
		bed = frappe.get_doc("Healthcare Service Unit", self.bed)
		bed.operational_readiness = MAINTENANCE
		bed.flags.via_operational_readiness_transition = True
		bed.save(ignore_permissions=True)
		args = deliver.call_args[0]
		self.assertEqual(EVENT_MAINTENANCE_ASSIGNED, args[0])

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications._send_in_app",
		return_value=None,
	)
	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.resolve_recipients",
		return_value=["Administrator"],
	)
	def test_transfer_approval_pending_notification(self, _recipients, _in_app):
		notify_transfer_approval_pending(
			self.bed,
			reference_doctype="Healthcare Service Unit",
			reference_name=self.bed,
		)
		self.assertTrue(
			frappe.db.exists(
				"Bed Event Notification Log",
				{"event_type": EVENT_TRANSFER_APPROVAL_PENDING, "delivery_status": STATUS_SENT},
			)
		)

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications._send_in_app",
		return_value=None,
	)
	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.resolve_recipients",
		return_value=["Administrator"],
	)
	def test_reservation_expiry_releases_bed(self, _recipients, _in_app):
		bed = frappe.get_doc("Healthcare Service Unit", self.bed)
		bed.operational_readiness = RESERVED
		bed.bed_reserved_until = add_to_date(now_datetime(), hours=-1)
		bed.flags.via_operational_readiness_transition = True
		bed.save(ignore_permissions=True)

		process_expired_bed_reservations()

		self.assertEqual(
			VACANT, frappe.db.get_value("Healthcare Service Unit", self.bed, "operational_readiness")
		)
		self.assertTrue(
			frappe.db.exists(
				"Bed Event Notification Log",
				{"event_type": EVENT_RESERVATION_EXPIRED, "delivery_status": STATUS_SENT},
			)
		)

	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications._send_in_app",
		side_effect=RuntimeError("notify down"),
	)
	@patch(
		"healthcare.healthcare.bed_management.bed_event_notifications.resolve_recipients",
		return_value=["Administrator"],
	)
	def test_notification_failure_does_not_raise_to_caller(self, _recipients, _in_app):
		bed = frappe.get_doc("Healthcare Service Unit", self.bed)
		bed.operational_readiness = CLEANING
		bed.flags.via_operational_readiness_transition = True
		bed.save(ignore_permissions=True)
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", self.bed, "operational_readiness")
		)
