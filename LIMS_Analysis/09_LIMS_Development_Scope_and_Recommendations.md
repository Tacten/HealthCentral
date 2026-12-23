# LIMS development scope and recommendations

## Purpose

This note recommends how to treat the gaps.
It does not set dates or effort.
Timeline numbers in the source files stay source claims.

## Keep three scopes separate

1. Hospital lab inside current Biograph.
2. Diagnostic-centre MVP from the Tacten master list.
3. Diagnostic network from the Diagnostic workbook and checklist.

Do not merge these scopes until the client confirms the baseline.

## Treatment by gap type

Reuse Patient, Item, Price List, Sales Invoice, ERPNext stock, users, print, and the Observation result model.

Configure Healthcare Settings, naming series, roles, permissions, and print formats.

Enhance Sample Collection, Observation permissions, Diagnostic Report release, and the verified defects.

Build accession, rejection, redraw, aliquot, custody, worklists, TAT, and storage if those items stay in the chosen scope.

Integrate analyzers, CDP, FHIR, and ABDM only after the client confirms those interfaces.

## Defects to fix before new lab build

1. Point Lab Test Print at `lab_test_approval_required`.
2. Make the Service Request form check `completed-Request Status`.
3. Make the Lab Test picker use the stored Service Request status and template DocType.
4. Stop `update_service_request_status` from writing `status=None`.
5. Restore the Sample Collection submit check, or replace it with an approved rule.
6. Give Laboratory User the Observation, Specimen, and Diagnostic Report access that the chosen workflow needs.

## Conflicts that stay open

- Proposal text says about 24 weeks. The Diagnostic plan ends at week 82.
- The checklist, proposal, and Diagnostic workbook treat QC and Westgard as core. Two Tacten workbooks mark QC Post-MVP.
- Diagnostic discovery includes histopathology and NGS. The feature catalogue marks histopathology Never or Low.
- Diagnostic rollout includes migration. The Tacten proposal lists migration as out of scope.
- Tacten plans name React, Medplum, and a phlebo app. Current Biograph uses Frappe Desk and the patient portal.
- The compliance note names 21 CFR Part 11, HIPAA, and CLIA. Applicability to this client is unconfirmed.
- Design documents say barcode support is missing. Current code sets Specimen barcode to the Specimen name.

## Recommendation

Start with a baseline decision.
Then fix the verified defects and permission gaps.
Then build only the scope the client confirms.
Do not treat Tacten design documents as approved client requirements.
Do not treat software features as proof of accreditation.
