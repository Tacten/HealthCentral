# LIMS AS-IS technical assessment

## Scope

This assessment records the laboratory capability in the HealthCentral repository.
The review used branch `develop` at commit `5e6aad55`.
The commit time is 23 December 2026, 12:48 IST.
The working tree was clean at the start of the review.

Biograph is the Healthcare app in this repository.
There is no LIMS app and no LIMS folder.
Live site settings, Role Permission Manager rows, and Workflow records were not inspected.

## Architecture

Laboratory work uses two parallel paths.

The legacy path uses Lab Test Template, Service Request, Lab Test, and optional Sample Collection.
The modern path uses Observation Template, Service Request, Sample Collection, Specimen, Observation, and Diagnostic Report.

Healthcare Settings control which path starts from a Sales Invoice.
The settings are `create_lab_test_on_si_submit`, `create_observation_on_si_submit`, and `create_sample_collection_for_lab_test`.
`process_service_request_only_if_paid` can block Service Request processing until payment.
`lab_test_approval_required` controls Lab Test approval buttons.
`show_diagnostics_tab` controls a diagnostics tab.

Patient Encounter submit creates Service Requests.
It does not create Lab Tests or Observations by itself.

## Roles and permissions

`setup.py` creates the roles Laboratory User and LabTest Approver.

DocType JSON permissions show this pattern:

- Laboratory User can use Lab Test, Lab Test Template, and Sample Collection.
- Laboratory User is absent from Observation, Observation Template, Diagnostic Report, Specimen, Sample Type, and Service Request.
- Diagnostic Report JSON grants System Manager only.
- Observation Template JSON grants System Manager only.
- Observation also grants Healthcare Administrator, LabTest Approver, Physician, and Nursing User.

`hooks.py` has no lab `permission_query_conditions`.
Bed management DocTypes have those query conditions.
The repository has no Workflow fixtures for lab documents.
`diagnostic_report.py` looks up a Workflow named Diagnostic Report.
That Workflow may exist only on a live site.

## Document behavior

Lab Test submit sets status to Completed.
If approval is required, a LabTest Approver can approve or reject a submitted Lab Test.

Sample Collection statuses are Pending, Partly Collected, and Collected.
The `before_submit` check that all samples are Collected is commented out.
Sample Collection submit marks linked Service Requests completed.
Sample Collection cancel deletes linked Diagnostic Reports.

Specimen `after_insert` sets `barcode` to the Specimen name.
Specimen status values exist and are unused in the reviewed Python.

Observation statuses include Registered, Preliminary, Approved, and Rejected.
Approval submits the Observation.
Rejection cancels it and inserts a replacement draft.
Reference-range flags appear only when the matched template band has Show Indicator on Report.

Diagnostic Report is not submittable in its JSON.
Its status options include Open, Pending Review, Partially Approved, Approved, and Rejected.

## Print, portal, and reports

Print formats exist for Lab Test, Diagnostic Report, Sample ID, and Specimen Barcode.
The only lab report found is Lab Test Report.
The patient portal lists diagnostic orders whose Service Request template is Observation Template.

## Verified defects

1. Lab Test Print checks `require_test_result_approval`. The Healthcare Settings field is `lab_test_approval_required`.
2. The Service Request form hides create buttons when status equals `Completed`. Code stores completion as `completed-Request Status`.
3. The Lab Test Service Request picker filters status `Active` and template DocType `Lab Test template`. Service Request status is a Code Value link. Another Lab Test script uses `Lab Test Template`.
4. `update_service_request_status` writes `status=None` when called after insert.
5. Sample Collection can submit while samples are not all Collected.
6. Collection code reviewed here does not assign `collected_by`.

## What the repository does not contain

The repository has no accession workstation, rejection workflow, redraw, aliquot, chain of custody, department worklist, QC, Westgard, instrument interface, reagent consumption, TAT report, or specimen archive.
No lab scheduler job exists in `hooks.py`.

## Evidence limit

This assessment uses repository code and DocType JSON.
It does not use a running site.
A live site may have extra permissions, print formats, or workflows.
Those site changes are outside this review.
