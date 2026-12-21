# Copyright (c) 2025, Tacten and contributors

from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.report.bed_operational_kpis.bed_operational_kpis import execute
from healthcare.tests.utils import HealthcareTestSuite


class TestBedOperationalKPIsReport(HealthcareTestSuite):
	def test_report_lists_all_metric_rows(self):
		create_beds("_Test KPI Report")
		_columns, rows = execute({})
		metrics = {row["metric"] for row in rows}
		self.assertIn("Bed Occupancy Rate (%)", metrics)
		self.assertIn("Avg Bed Turnaround (hours)", metrics)
		self.assertIn("Avg Cleaning Duration (hours)", metrics)
		self.assertEqual(6, len(rows))
