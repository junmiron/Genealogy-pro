/** Where a printed page lives (Task 2.2; SPEC §9: one renderer for a conclusion).

The server renders the report; the browser only links to it. These two functions exist so the link
is built in one place: a person page and a chain panel that each spelled out their own URL would
drift, and a wrong URL prints nothing — a silent failure on the one page a researcher hands to a
relative.
*/

export function reportUrl(personId: string): string {
  return `/api/persons/${encodeURIComponent(personId)}/report`;
}

export function argumentUrl(claimId: string): string {
  return `/api/claims/${encodeURIComponent(claimId)}/argument`;
}
