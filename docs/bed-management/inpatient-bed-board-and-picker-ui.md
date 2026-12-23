# Inpatient Bed Board and visual bed picker

End-user oriented notes for the P1/P2 Bed Management desk UX.

## Inpatient Bed Board

Open **Inpatient Bed Board** from the Healthcare workspace.

- Each bed card shows **operational readiness** (colour pill), patient or reservation when permitted, and **attribute pills** (bed category, isolation level, gender suitability, **O₂** and **Vent** when equipped).
- Filter to a **single ward** (not “All inpatient beds”). Bed administrators see **Add bed** to create an inpatient Healthcare Service Unit in that ward.
- **Click a bed card** (not the bed name link) to select it. A toolbar appears for:
  - Start maintenance / block / unblock (same rules as on Healthcare Service Unit)
  - Reserve bed (when reservations are enabled)
  - Edit bed attributes, including oxygen and ventilator flags (administrators and ward nurses with metadata permission)
  - Open the full bed record

Patient **admit and transfer** still start from **Inpatient Record** unless your site adds board shortcuts later.

## Order Admission (Patient Encounter)

On **Patient Encounter**, **Order Admission** shows a **bed capacity strip**: one chip per inpatient **Service Unit Type** with **allocatable / total** counts (same open pool rules as admit). Click a chip to set **Service Unit Type**.

## Admit and Transfer dialogs

On **Inpatient Record**, **Admit** and **Transfer** show a **tile grid** of beds instead of only a Service Unit link list.

- Choose **Bed Type** first; the header shows how many beds are **allocatable** (e.g. 3/8).
- Tiles use a bed icon, readiness colour, and attribute pills. Select one tile; the hidden Service Unit field is set for the server.

Requires `bench build --app healthcare` after upgrade so desk bundles include the new JavaScript.

See also: [Bed Management User Guide](../../wiki/BED-MANAGEMENT-USER-GUIDE.md) (wiki).