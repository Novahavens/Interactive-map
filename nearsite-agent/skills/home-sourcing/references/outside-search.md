# Outside search

Use when our database is short. The only outside site in automated search is Furnished Finder. Zillow, Trulia, Airbnb and VRBO are not searched automatically; an account manager may add one of those by hand, and it is then marked with its own source.

Search radius: start within 5 miles of the claim's address, then widen to 10, 15 and 20 miles (config `sourcing.radius_steps_mi`), and only when the result is still short. Never go past 20 miles (config `sourcing.stretch_radius_mi`).

For each search:
- Search the claim's city and zip, the requested bedrooms or more, dates covering move-in to move-out, pets if the claim has pets.
- Prefer a structured search (Firecrawl search) over a browser. Use a browser only to read a page a fetch can't.
- Never message a host from this skill. Outreach is a separate step that a person approves.
- Record: listing_url, title, host name if shown, monthly price (or nightly × 30), bedrooms, bathrooms, distance from the claim's zip, pets allowed (true/false/unknown), availability as shown.
- Skip listings whose title or host reads like a management company (config `sourcing.avoid_keywords`).

Mark every outside home `source` = the site name and `availability` = "unverified" until the landlord confirms.
