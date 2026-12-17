# Copyright (c) 2025, Tacten and contributors

from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.report.bed_occupancy_rate.bed_occupancy_rate import execute
from healthcare.tests.utils import HealthcareTestSuite


class TestBedOccupancyRateReport(HealthcareTestSuite):
	def test_report_returns_single_summary_row(self):
		create_beds("_Test Occ Report")
		_columns, data = execute({})
		self.assertEqual(1, len(data))
		self.assertIn("bed_occupancy_rate", data[0])
		self.assertIn("population", data[0])
