# LIMS NABH compliance analysis

## Primary source

The primary NABH source is the attached file `NABH Standards for HIS and EMR Systems`, V12.1, 14 September 2024.
The file has 182 pages.
Many pages are images.
Text extraction returned headers, page numbers, and some sentences.
Unread body text is not filled from memory.

## Verified statements from the attached PDF

- Printed page 11: the system manages patient registration and referral processes.
- Printed page 15: the system supports patient appointments and practitioner schedules.
- Printed page 19: the system handles radiology test orders and samples.
- Later pages cover admission, discharge, patient information, feedback, and supply chain.
- Indicator text requires laboratory and imaging waiting time.
- Indicator text requires a count of laboratory reporting errors, including amendments after sign-off and release.
- Indicator text requires a laboratory and radiology safety-precaution audit.
- DIS 2.c refers to firewall monitoring of network traffic.

Printed pages 16 to 18 sit between appointments and radiology.
Those pages did not yield body text.
The laboratory standard on those pages is not confirmed from the attached file.

## Supporting documents

Two public NABH documents help locate likely laboratory elements.
They do not replace the attached V12.1 file.

- Draft HIS/EMR standards, July 2024.
- Test Cases for NABH Digital Health Standard, 1st Edition, September 2024.

Both use AAC.3, "The system handles laboratory test orders and samples."
The test cases list AAC.3.a through AAC.3.n, COP.1.f, and COP.1.i.
Those identifiers stay provisional until the attached V12.1 pages are readable.

## Current fit against provisional laboratory elements

Registration, appointments, order entry, specimen identity, label print, reference-range flags, notification fields, and portal report view are partial.
Specimen tracking, damaged-sample marking, repeat flags, non-editable signed final report, diagnosis order sets, and ABHA linkage of lab reports are not implemented.
ABHA capture on Patient is a separate ABDM feature.

## Other standards in the pack

The checklist cites ISO 15189:2022, NABL 112, and CAP.
Those citations belong to laboratory accreditation.
They are not clause numbers from the attached HIS/EMR PDF.

The compliance note cites 21 CFR Part 11, HIPAA, CLIA, CAP, ISO 15189, ISO 17025, GxP, and GDPR.
Applicability to this client is unconfirmed.

NABH medical laboratory standards were not in the attached pack.
Confirm whether those standards also apply.

## Accreditation limit

Software can support a standard.
Software alone does not accredit a laboratory or a hospital.
HIS/EMR certification and laboratory accreditation are separate decisions.
Confirm which target this project must meet.

## Analysis limit

Clause-level mapping of unread V12.1 pages is incomplete.
A later review must read those pages before anyone treats AAC.3 identifiers as confirmed V12.1 clauses.
