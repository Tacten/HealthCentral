# LIMS TO-BE workflows

## Status of this note

These workflows come from the checklist, the Diagnostic workbook, and the feature catalogue.
They are analysis targets.
They are not an approved design.
Tacten architecture names such as React, Medplum, and a phlebo app stay recommendations until the client confirms them.

## Target operating flow

1. Register the patient or B2B visit.
2. Capture consent and create the order and bill.
3. Collect or receive the sample.
4. Print the barcode and record collector, time, and sample condition.
5. Pack, dispatch, track, and receive the sample at the processing lab.
6. Accession the sample.
7. Accept or reject the sample.
8. Create aliquots when the tests need them.
9. Route accepted samples to the department worklist.
10. Run QC before patient results.
11. Capture instrument or manual results.
12. Review flags, delta checks, and critical values.
13. Let the authorized signatory approve the result.
14. Release the report and notify the authorized recipient.
15. Archive the specimen and record TAT.

## Exception flows

Redraw starts when collection or receipt rejects a sample.
Rerun starts when a result fails review or instrument rules.
Amendment starts after a released report needs a correction.
Outsource starts when the processing lab sends a test to another lab.
Discard starts when retention ends.

Each exception needs a reason, a user, a time, and a link to the original sample or report.

## Scope variants

Hospital lab variant: keep Encounter, Service Request, Sample Collection, Observation, and Diagnostic Report.
Add accession, rejection, worklist, approval control, and report release on that path.

Diagnostic MVP variant: add the Tacten master items for accession, worklist, result entry, approval, report preview, device ingest, and pickup list.

Diagnostic network variant: add B2B registration, logistics, QC, bidirectional analyzers, storage, and the integrations named in the Diagnostic workbook.

The client must choose the variant.
This analysis does not choose it.
