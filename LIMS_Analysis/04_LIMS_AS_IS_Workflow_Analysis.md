# LIMS AS-IS workflow analysis

## Method

This note records workflows that the code actually runs.
It does not assume a textbook LIMS flow.
Each step cites the current `develop` code.

## Legacy Lab Test path

1. A user or upstream document creates a Service Request for a Lab Test Template.
2. A Lab Test is created from that request, or from Sales Invoice submit when `create_lab_test_on_si_submit` is on.
3. If `create_sample_collection_for_lab_test` is on, Lab Test creation can create a Sample Collection.
4. A Laboratory User enters results on the Lab Test child tables.
5. Submit sets Lab Test status to Completed and marks the Service Request `completed-Request Status`.
6. If `lab_test_approval_required` is on, a LabTest Approver can approve or reject the submitted Lab Test.
7. Lab Test Print produces the worksheet or report.

The Lab Test form picker for Service Request uses filters that do not match the stored status and template names.
That picker can hide valid requests.

## Modern Observation path

1. A Service Request points at an Observation Template.
2. Sample Collection is created from the request, or from Sales Invoice submit when `create_observation_on_si_submit` is on.
3. Collection creates Specimen records and Observation records.
4. Specimen barcode becomes the Specimen name.
5. A user enters Observation results.
6. Observation validate sets Preliminary when a result exists.
7. Approval submits the Observation.
8. Rejection cancels the Observation and creates a new draft.
9. Diagnostic Report status moves among Open, Partially Approved, and Approved as Observations change.
10. The portal or Diagnostic Report print shows the report.

Sample Collection submit marks related Service Requests completed.
The check that every sample is Collected is commented out.

## Encounter path

Patient Encounter submit calls `make_service_request`.
The encounter creates Service Requests only.
Lab documents start later from the Service Request or from invoice settings.

## Invoice path

Sales Invoice submit calls `manage_invoice_submit_cancel`.
That hook can create Lab Tests, or Sample Collection and Observation, from the settings named above.

## Status values that the screens and code do not share

Service Request status is a Code Value.
Code writes `completed-Request Status` and `active-Request Status`.
The Service Request form script checks the word `Completed`.
The Lab Test picker checks the word `Active`.

## Workflow records

The repository has no lab Workflow fixture.
Diagnostic Report code can read a live Workflow if one exists on the site.
This review did not inspect a live site.

## Flow that the code does not run

The code does not run accession, sample rejection, redraw, aliquot, dispatch, receipt, department worklist, QC lockout, instrument download, critical-value read-back, or TAT breach handling.
Those steps appear in the checklist and Diagnostic workbook.
They are target operations, not current Biograph workflows.
