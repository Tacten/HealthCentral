# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from healthcare.healthcare.bed_management.operational_readiness import CLEANING, MAINTENANCE, RESERVED, VACANT
from healthcare.healthcare.bed_management.ward_scope import user_may_view_service_unit

EVENT_RESERVATION_EXPIRED = "Reservation Expired"
EVENT_CLEANING_ASSIGNED = "Cleaning Assigned"
EVENT_MAINTENANCE_ASSIGNED = "Maintenance Assigned"
EVENT_TRANSFER_APPROVAL_PENDING = "Transfer Approval Pending"

BED_EVENT_TYPES = (
	EVENT_RESERVATION_EXPIRED,
	EVENT_CLEANING_ASSIGNED,
	EVENT_MAINTENANCE_ASSIGNED,
	EVENT_TRANSFER_APPROVAL_PENDING,
)

DEFAULT_EVENT_ROLES: dict[str, tuple[str, ...]] = {
	EVENT_RESERVATION_EXPIRED: ("Healthcare Administrator", "Nursing User"),
	EVENT_CLEANING_ASSIGNED: ("Healthcare Administrator", "Nursing User"),
	EVENT_MAINTENANCE_ASSIGNED: ("Healthcare Administrator", "Nursing User"),
	EVENT_TRANSFER_APPROVAL_PENDING: ("Healthcare Administrator", "Nursing User", "Physician"),
}

CHANNEL_IN_APP = "In App"
CHANNEL_EMAIL = "Email"

STATUS_SENT = "Sent"
STATUS_SKIPPED = "Skipped"
STATUS_FAILED = "Failed"


def get_event_setting(event_type: str) -> dict | None:
	settings = frappe.get_all(
		"Bed Event Notification Setting",
		filters={
			"parent": "Healthcare Settings",
			"parenttype": "Healthcare Settings",
			"event_type": event_type,
		},
		fields=["event_type", "enable_in_app", "enable_email", "notify_roles"],
		limit=1,
	)
	return settings[0] if settings else None


def _known_roles() -> frozenset[str]:
	return frozenset(frappe.get_all("Role", pluck="name"))


def _roles_for_event(event_type: str, setting: dict | None) -> tuple[str, ...]:
	if setting and (setting.get("notify_roles") or "").strip():
		raw = tuple(role.strip() for role in setting["notify_roles"].split(",") if role.strip())
		known = _known_roles()
		return tuple(role for role in raw if role in known)
	return DEFAULT_EVENT_ROLES.get(event_type, ("Healthcare Administrator",))


def _channel_flags(setting: dict | None) -> tuple[bool, bool]:
	if not setting:
		return True, False
	return bool(setting.get("enable_in_app")), bool(setting.get("enable_email"))


def _users_with_roles(roles: tuple[str, ...]) -> list[str]:
	if not roles:
		return []
	has_role = frappe.qb.DocType("Has Role")
	user = frappe.qb.DocType("User")
	rows = (
		frappe.qb.from_(has_role)
		.inner_join(user)
		.on(has_role.parent == user.name)
		.select(has_role.parent)
		.distinct()
		.where(has_role.role.isin(roles))
		.where(user.enabled == 1)
		.where(user.user_type == "System User")
		.run(pluck=True)
	)
	return rows or []


def resolve_recipients(event_type: str, service_unit: str) -> list[str]:
	setting = get_event_setting(event_type)
	roles = _roles_for_event(event_type, setting)
	candidates = _users_with_roles(roles)
	return [user for user in candidates if user_may_view_service_unit(service_unit, user=user)]


def _bed_label(service_unit: str) -> str:
	return (
		frappe.db.get_value("Healthcare Service Unit", service_unit, "healthcare_service_unit_name")
		or service_unit
	)


def _patient_line(patient: str | None, user: str) -> str:
	if not patient:
		return ""
	if not frappe.has_permission("Patient", "read", patient, user=user):
		return ""
	patient_name = frappe.db.get_value("Patient", patient, "patient_name")
	if not patient_name:
		return ""
	return _("Patient: {0}").format(patient_name)


def build_notification_content(event_type: str, context: dict, *, user: str) -> tuple[str, str]:
	service_unit = context["service_unit"]
	bed = _bed_label(service_unit)
	patient_line = _patient_line(context.get("patient"), user)

	if event_type == EVENT_RESERVATION_EXPIRED:
		subject = _("Bed reservation expired — {0}").format(bed)
		body = _("The reservation on bed {0} has expired and the bed is no longer held.").format(bed)
	elif event_type == EVENT_CLEANING_ASSIGNED:
		subject = _("Cleaning assigned — {0}").format(bed)
		body = _("Bed {0} is now in cleaning status.").format(bed)
	elif event_type == EVENT_MAINTENANCE_ASSIGNED:
		subject = _("Maintenance — {0}").format(bed)
		body = _("Bed {0} is now in maintenance status.").format(bed)
	elif event_type == EVENT_TRANSFER_APPROVAL_PENDING:
		subject = _("Transfer approval pending — {0}").format(bed)
		ref = context.get("reference_name") or ""
		body = _("A transfer request ({0}) needs approval for bed {1}.").format(ref, bed)
	else:
		subject = _("Bed event — {0}").format(bed)
		body = _("A bed management event occurred for {0}.").format(bed)

	if patient_line:
		body = f"{body}\n{patient_line}"
	return subject, body


def _log_delivery(
	*,
	event_type: str,
	channel: str,
	recipient: str,
	service_unit: str,
	subject: str,
	status: str,
	error: str | None = None,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
) -> None:
	frappe.get_doc(
		{
			"doctype": "Bed Event Notification Log",
			"event_type": event_type,
			"channel": channel,
			"recipient": recipient,
			"service_unit": service_unit,
			"subject": subject,
			"delivery_status": status,
			"error_message": error,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
		}
	).insert(ignore_permissions=True)


def _send_in_app(user: str, subject: str, context: dict) -> None:
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	enqueue_create_notification(
		[user],
		{
			"type": "Alert",
			"document_type": "Healthcare Service Unit",
			"document_name": context["service_unit"],
			"subject": subject,
		},
	)


def _send_email(user: str, subject: str, body: str) -> None:
	email = frappe.db.get_value("User", user, "email")
	if not email:
		raise ValueError("User has no email address")
	frappe.sendmail(recipients=[email], subject=subject, message=body.replace("\n", "<br>"), delayed=True)


def deliver_bed_event(event_type: str, context: dict) -> None:
	"""Deliver configured notifications without failing the caller's transaction."""
	try:
		_deliver_bed_event(event_type, context)
	except Exception:
		frappe.log_error(title=_("Bed event notification delivery failed"))


def _deliver_bed_event(event_type: str, context: dict) -> None:
	if event_type not in BED_EVENT_TYPES:
		return
	if not context.get("service_unit"):
		return

	setting = get_event_setting(event_type)
	enable_in_app, enable_email = _channel_flags(setting)
	service_unit = context["service_unit"]
	reference_doctype = context.get("reference_doctype")
	reference_name = context.get("reference_name")

	if not enable_in_app and not enable_email:
		_log_delivery(
			event_type=event_type,
			channel=CHANNEL_IN_APP,
			recipient="",
			service_unit=service_unit,
			subject=event_type,
			status=STATUS_SKIPPED,
			error=_("Notifications disabled for this event type"),
			reference_doctype=reference_doctype,
			reference_name=reference_name,
		)
		return
	recipients = resolve_recipients(event_type, service_unit)

	for user in recipients:
		subject, body = build_notification_content(event_type, context, user=user)
		if enable_in_app:
			try:
				_send_in_app(user, subject, context)
				_log_delivery(
					event_type=event_type,
					channel=CHANNEL_IN_APP,
					recipient=user,
					service_unit=service_unit,
					subject=subject,
					status=STATUS_SENT,
					reference_doctype=reference_doctype,
					reference_name=reference_name,
				)
			except Exception as err:
				_log_delivery(
					event_type=event_type,
					channel=CHANNEL_IN_APP,
					recipient=user,
					service_unit=service_unit,
					subject=subject,
					status=STATUS_FAILED,
					error=frappe.as_unicode(err),
					reference_doctype=reference_doctype,
					reference_name=reference_name,
				)

		if enable_email:
			try:
				_send_email(user, subject, body)
				_log_delivery(
					event_type=event_type,
					channel=CHANNEL_EMAIL,
					recipient=user,
					service_unit=service_unit,
					subject=subject,
					status=STATUS_SENT,
					reference_doctype=reference_doctype,
					reference_name=reference_name,
				)
			except Exception as err:
				_log_delivery(
					event_type=event_type,
					channel=CHANNEL_EMAIL,
					recipient=user,
					service_unit=service_unit,
					subject=subject,
					status=STATUS_FAILED,
					error=frappe.as_unicode(err),
					reference_doctype=reference_doctype,
					reference_name=reference_name,
				)

	if not recipients:
		_log_delivery(
			event_type=event_type,
			channel=CHANNEL_IN_APP,
			recipient="",
			service_unit=service_unit,
			subject=event_type,
			status=STATUS_SKIPPED,
			error=_("No eligible recipients"),
			reference_doctype=reference_doctype,
			reference_name=reference_name,
		)


def notify_operational_readiness_change(service_unit: str, from_state: str, to_state: str) -> None:
	if from_state == to_state:
		return
	if to_state == CLEANING:
		deliver_bed_event(EVENT_CLEANING_ASSIGNED, {"service_unit": service_unit})
	elif to_state == MAINTENANCE:
		deliver_bed_event(EVENT_MAINTENANCE_ASSIGNED, {"service_unit": service_unit})


def notify_transfer_approval_pending(
	service_unit: str,
	*,
	reference_doctype: str,
	reference_name: str,
	patient: str | None = None,
) -> None:
	deliver_bed_event(
		EVENT_TRANSFER_APPROVAL_PENDING,
		{
			"service_unit": service_unit,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"patient": patient,
		},
	)


def default_reservation_expiry() -> str:
	hours = frappe.db.get_single_value("Healthcare Settings", "bed_reservation_grace_hours") or 24
	return add_to_date(now_datetime(), hours=int(hours))


def ensure_reserved_until(service_unit_doc) -> None:
	if service_unit_doc.operational_readiness != RESERVED:
		return
	if service_unit_doc.bed_reserved_until:
		return
	service_unit_doc.bed_reserved_until = default_reservation_expiry()


def reservation_window_elapsed(bed_reserved_until, *, now=None) -> bool:
	now = now or now_datetime()
	if not bed_reserved_until:
		return True
	return get_datetime(bed_reserved_until) < get_datetime(now)


def process_expired_bed_reservations() -> None:
	"""Scheduled job: notify and release beds past their reservation window."""
	now = now_datetime()
	candidates = frappe.get_all(
		"Healthcare Service Unit",
		filters={
			"inpatient_occupancy": 1,
			"operational_readiness": RESERVED,
		},
		fields=["name"],
	)
	for row in candidates:
		try:
			_release_expired_reservation(row.name, now=now)
		except Exception:
			frappe.log_error(title=_("Failed to release expired bed reservation"))


def _release_expired_reservation(service_unit: str, *, now=None) -> None:
	"""Release one expired reservation; safe under concurrent schedulers."""
	from healthcare.healthcare.bed_management.bed_reservation import RESERVATION_ACTIVE

	now = now or now_datetime()
	active_reservation = frappe.db.get_value(
		"Bed Reservation",
		{"service_unit": service_unit, "status": RESERVATION_ACTIVE, "docstatus": 1},
		["name", "expires_on"],
		as_dict=True,
	)
	if active_reservation:
		if get_datetime(active_reservation.expires_on) > get_datetime(now):
			return
		# Doc-based expiry is handled by expire_due_bed_reservations().
		return

	doc = frappe.get_doc("Healthcare Service Unit", service_unit, for_update=True)
	if doc.operational_readiness != RESERVED or not reservation_window_elapsed(
		doc.bed_reserved_until, now=now
	):
		return

	patient = doc.bed_reserved_for_patient
	doc.operational_readiness = VACANT
	doc.bed_reserved_until = None
	doc.bed_reserved_for_patient = None
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = _("Reservation expired")
	doc.save(ignore_permissions=True)

	deliver_bed_event(
		EVENT_RESERVATION_EXPIRED,
		{"service_unit": service_unit, "patient": patient},
	)
