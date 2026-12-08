# API keys

Let another platform read from AddaxAI Connect. You make a key in the app and choose what it may read. A key reads camera details, and adds cameras when you allow that. It can't read photos or detections, and it can't change or remove anything.

## Make a key

You need to be a project admin.

1. Open the project and go to Integrations, then API keys.
2. Click Create key.
3. Type the name of the platform that gets the key.
4. Choose the permissions.
5. Choose when the key expires.
6. Click Create key and copy the key. It is not shown again.

There are three permissions. Read camera details gives the status, battery, SD card, SIM expiry date, tags and custom fields of every camera in the project. Custom fields hold whatever your project keeps there, often the number of the SIM card. Read camera locations adds where each camera stands, with the site name and the coordinates. Add cameras lets the other platform register new cameras in the project, so nobody has to import them by hand. It can't change or remove a camera.

A key stops working on the day it expires. Two weeks before, a line shows up under Needs attention. To replace a key, make a new one, put it in the other platform and then revoke the old one.

## Revoke a key

Open the menu at the end of the row and click Revoke. The key stops working at once and leaves the list. You can't undo this.

## Server keys

A server admin can make a key for the whole server, under Server API keys in the account menu. A server key works in every project on the server, also in projects that are added later. Project admins see these keys on their own API keys page, with a lock. Only a server admin can revoke them.

## Use the key

This part is for the developer of the other platform. Send the key with every request in the `Authorization` header.

```bash
curl -H "Authorization: Bearer aac_your_key" \
  https://your-server.example/api/v1/cameras
```

```json
{
  "cameras": [
    {
      "id": 31,
      "camera_id": "861943071188840",
      "project": {"id": 4, "name": "Namibia"},
      "status": "active",
      "battery_percentage": 82,
      "last_report_at": "2026-12-07T06:00:00+02:00",
      "sim_expiry_date": "2027-03-01",
      "low_battery": false,
      "custom_fields": {"SIM ICCID": "8931..."},
      "site": null,
      "gps": null
    }
  ]
}
```

`site` and `gps` are only filled for a key with the Read camera locations permission. Times are the camera's own clock, in the timezone of the server. Retired cameras are not in the list. With a server key, add `?project_id=4` to get one project.

### Add cameras

A key with the Add cameras permission registers cameras, so the project accepts their photos.

```bash
curl -X POST https://your-server.example/api/v1/cameras \
  -H "Authorization: Bearer aac_your_key" \
  -H "Content-Type: application/json" \
  -d '{"cameras": [{"camera_id": "861943071188840", "sim_expiry_date": "2027-03-01", "custom_fields": {"SIM ICCID": "8931..."}}]}'
```

```json
{
  "project": {"id": 4, "name": "Namibia"},
  "results": [
    {"camera_id": "861943071188840", "result": "added", "id": 31, "reason": null}
  ]
}
```

Every camera gets its own result. `added` means the camera is new in the project. `exists` means it was there already and is left as it was, so you can send the same list again. `refused` comes with a reason, for example a camera ID that is in use in another project. Only `camera_id` is needed, and a call holds at most 500 cameras. Custom field values are text, so send a number in quotes. With a server key, send the `project_id` along in the body.

### Fields and errors

Every field is described at `/api/v1/docs` on your own server. Fields can be added later, but a field is never renamed or removed.

| Answer | Meaning |
|---|---|
| 400 | A server key added cameras without a `project_id` |
| 401 | The key is missing, wrong, expired or revoked |
| 403 | The key doesn't have the permission, or is not for that project |
| 422 | The request is not valid. The answer says which field |
| 429 | More than 600 requests in a minute from one address |
