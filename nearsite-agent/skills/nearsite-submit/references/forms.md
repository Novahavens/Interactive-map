# Nearsite form map

**Not yet confirmed against the live portal.** This field list was written from notes, before anyone ran a `look` on the real forms. Treat every label below as a best guess until a `look` run has read the forms and a person has compared its report with this page. A run that types stops, and saves nothing, when a listed field or option is not on the form or the form requires a field that is not listed here.

The labels in this file are the ones the run specs use (`lib/nearsite_core/browser_submit.py`, `ADD_PROPERTY_FIELDS` and `PROPOSAL_FIELDS`). When a look shows a different label, a person corrects both places together.

## Add property (Properties → Add property)

| Field on the page | Report key | Payload value |
|---|---|---|
| Property type | property_type | property_type (Single Family House, Apartment, Town House, Condo) |
| Location | location | location (full address) |
| Property name | property_name | property_name (street only) |
| Area (sq ft) | area_sqft | area_sqft |
| Furnishing | furnishing | furnishing = Furnished |
| Bedrooms | bedrooms | bedrooms |
| Bed sizes, one per bedroom | bed_sizes | bed_sizes, in order |
| Bathrooms | bathrooms | bathrooms |
| Full kitchens | full_kitchens | full_kitchens |
| Living rooms | living_rooms | living_rooms |
| In-unit laundry | in_unit_laundry | in_unit_laundry |
| Attached garages | attached_garages | attached_garages |
| Max guests | max_guests | max_guests |
| Parking availability | parking_availability | parking.availability |
| Parking type | parking_type | parking.type |
| Parking spaces | parking_spaces | parking.spaces |
| Dogs allowed | pets_dogs | pets.dogs (Yes or No) |
| Cats allowed | pets_cats | pets.cats (Yes or No) |
| ADA compliant | ada_compliant | ada_compliant (Yes or No) |
| Floor (apartments) | floor | floor |
| Unit amenities | unit_amenities | unit_amenities (tick only these) |
| Description | description | description (2,000 characters max) |
| Photos | (not entered by a run) | photos.source (up to 10; a person adds them) |

The run presses one button to finish: **Save**. Before it opens the form it searches our properties for the property name and stops if the name is already there.

## Proposal (/v2/provider/proposals/create/housing/{requestId})

1. Find property: search our inventory only, pick the one with exactly the property_name.
2. Create proposal:

| Field on the page | Report key | Payload value |
|---|---|---|
| Unit | unit_name | unit_name |
| Base rent (per day) | base_rent_per_day | base_rent_per_day |
| Security deposit | security_deposit | security_deposit |
| Misc fee, name and amount (repeat) | misc_fees | misc_fees |
| Utilities included | utilities_included | utilities.included (Yes or No) |
| Electric cap | electric_cap | utilities.electric_cap |
| Notice to vacate (days) | notice_to_vacate_days | notice_to_vacate_days |
| Background check | background_check | background_check (Yes or No) |
| Contact name | contact_name | contact_name |
| Contact number | contact_number | contact_number |
| Selling point | selling_point | selling_point |
| Description | description | description |
| Available from | available_from | available_from |

3. Review: the run compares every value on the screen with the value in its instruction. These must be shown, and equal: property name, base rent (per day), security deposit, notice to vacate, contact name, contact number, misc fees. Any other listed value must be equal when Review shows it. Only then does it press its one button: **Submit**. To move between steps it may press Next or Continue.

## What a look reports

For Add property and for the first screen of the proposal page: every field (label, type, whether it is required, the options of a drop-down or a set of tick boxes) and the label of every button. Under `not_reached` it names the steps it could not read without typing, choosing or saving; the later steps of the proposal are among them, so those labels stay unconfirmed until a person has read them.

Compare the look's report with the two tables above, line by line, and report:

- a label that reads differently on the page;
- a field on the page that is not listed here, above all a required one;
- an option we send that the page does not have (property type, parking, bed sizes, amenities);
- a button we name (Save, Submit, Next, Continue) that the page calls something else.

## Fees

Nearsite takes a 6% platform fee and the request's referral fee (usually 10%) out of the rate, which is why the quote is grossed up by 0.84.
