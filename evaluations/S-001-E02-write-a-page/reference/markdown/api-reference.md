# API reference

## Endpoints

| ID | Method | Path | Purpose |
|----|--------|------|---------|
| E1 | GET | `/parcels/{id}` | Return one parcel |
| E2 | POST | `/parcels` | Register a parcel |
| E3 | GET | `/parcels/{id}/events` | List the tracking events of a parcel |
| E4 | GET | `/parcels?state=sent\|delivered` | List the parcels in one of the given states |
| E5 | DELETE | `/parcels/{id}` | Cancel a parcel |

## Example

```bash
curl -H "Authorization: Bearer $TOKEN" https://api.parcel-tracker.example/parcels/42
```

## Errors

On status 429 a client takes three steps:

1. Wait as long as the `Retry-After` header says.
2. Repeat the request.
   - Send the same body.
   - Send the same idempotency key.
3. Give up after three attempts.

## See also

- [Status page](https://parcel-tracker.example/status)
- [Architecture](architecture.md)
