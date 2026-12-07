# 🚀 Deploying

[← README](../../README.md) · [All documentation](../README.md)

Hosting is **Vercel** → team *Nova Havens* → project **[nova-havens-map](https://vercel.com/nova-havens/nova-havens-map)** (framework preset **Next.js**), connected to this repository.

| You do | Vercel does |
|---|---|
| Push a branch or open a PR | Builds a **preview** (Vercel login required to view) |
| Merge to `main` | Builds and promotes to **production**: [nova-havens-map.vercel.app](https://nova-havens-map.vercel.app) |
| Change an environment variable | Nothing until the next deploy. `NEXT_PUBLIC_*` values are baked in at build time, so *Redeploy* |
| Need to undo | *Deployments → ⋯ → Instant Rollback* |

**Where production stands:** ask it. `GET https://nova-havens-map.vercel.app/api/health` answers `ok` and lists every feature switch. The cockpit and claims-agent code is deployed but switched off.

> [!WARNING]
> Previews use the real `MONDAY_API_TOKEN`, so *Add to claim* and *Send summary* on a preview write to real claims. Test on a claim in the testing group, or set `MONDAY_DRY_RUN=1` on the **Preview** environment only.

## Google Maps setup

1. Enable the **[Maps JavaScript API](https://console.cloud.google.com/apis/library/maps-backend.googleapis.com)** and the **[Places API (New)](https://console.cloud.google.com/apis/library/places.googleapis.com)**.
2. On the key, set **Website restrictions** to `https://nova-havens-map.vercel.app/*`, `https://nova-havens-map-nova-havens.vercel.app/*`, `https://nova-havens-map-git-main-nova-havens.vercel.app/*` and `http://localhost:3000/*`. Set **API restrictions** to those two APIs only.
3. Link **billing**, or the map shows *"For development purposes only"*.
4. *(Recommended)* Create a real **Map ID** and set `NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID`.

## Embedding in Monday

The app sends `Content-Security-Policy: frame-ancestors 'self' https://*.monday.com`, so it can live inside Monday:

```text
https://nova-havens-map.vercel.app/?claimId={claim item id}
```

`claim_id` and `itemId` work as aliases. Without an id, the map opens with the claims drawer one keystroke away.
