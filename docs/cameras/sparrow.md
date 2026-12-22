# SPARROW

A SPARROW unit is Microsoft's edge device for camera traps: a Raspberry Pi in the field with its own Wi-Fi for the cameras around it, and Starlink to reach your server. The cameras send their photos to the unit, and the unit sends them on to AddaxAI Connect. Building and installing the unit is in Microsoft's [assembly and setup guide](https://github.com/microsoft/SPARROW/tree/main/documentation). This page covers the part that connects it to your server.

<p style="text-align: center">
<img alt="A SPARROW unit on a dry hillside: a mast with a Starlink dish and a camera, and a solar panel in front of the box" src="https://github.com/user-attachments/assets/a8693009-764f-4fc6-ba9e-d9e4e374b4f4" width="385" />
<br>
<em>A SPARROW unit in the field. Photo: Microsoft AI for Good Lab, from <a href="https://arxiv.org/abs/2606.00108">arXiv:2606.00108</a>, CC BY 4.0.</em>
</p>

The unit talks to your server the way it talks to Microsoft's own Sparrow Studio, so nothing changes on the unit except the server address and the key.

## Switch it on for your server

Set `sparrow_enabled: true` in `ansible/host_vars/<server>.yml` and run the playbook. This starts the receiver for SPARROW units and opens it at `https://<your domain>/v1/`. A server without this setting has neither, and the receiver needs HTTPS.

## Connect a unit

Each unit needs its own key. Issue one on the server, with your email address:

```bash
cd /opt/addaxai-connect
docker compose exec sparrow-receiver sparrow-comm keys issue --project 1 --email <your email>
```

It prints the key once. The project number is the receiver's own and doesn't matter: a photo ends up in the project of its camera.

Then, on the unit, in the folder the setup script installed SPARROW in. These files belong to root, so edit them with sudo.

1. In `sparrow.env` and `starlink.env`, set `SERVER_BASE_URL=https://<your domain>/v1`.
2. Put the key in `sparrow/config/access_key.txt` and `starlink/config/access_key.txt`.
3. Register the unit with the key:

    ```bash
    curl -X POST https://<your domain>/v1/onboarding \
      -H "X-API-Key: <key>" -H "X-Email: <your email>" -H "Content-Type: application/json" \
      -d "{\"unit_id\": \"$(printf %s "$(cat /etc/unique_id)" | sha256sum | cut -c1-12)\"}"
    ```

4. Restart the containers: `sudo docker compose up -d --force-recreate`.

The answer to step 3 holds `"ok": true`. A unit that is already registered with this key gets `"idempotent": true`, which is fine too.

## Set up a camera

Name the camera after its serial number, because the name becomes its camera ID in AddaxAI Connect. For a Reolink, the serial number is the UID in the app's device info. You can copy it there and paste it as the camera's name. Then set its FTP upload to the unit:

| Setting | Value |
|---|---|
| Server | `10.42.0.1`, port `21` |
| Username and password | The FTP login you chose in the unit's setup script |
| Subfolders | Off |
| File type | Image |
| Image resolution | Clear |

Use FTP, not email: email photos from a Reolink are 896 × 512, over FTP they are 2880 × 1616. Last, add the camera on the Cameras page of your project with that serial number as its Camera ID, before it sends its first photo. A photo from a camera that isn't registered is rejected.

## What the units send

The unit can run its own AI and only send what it finds. By default it doesn't: it sends every photo, without boxes drawn in, and AddaxAI Connect does the detection like for any other camera. Three settings in the same host_vars file change this for all units on the server. The unit picks up a change within a minute.

| Setting | Default | What it does |
|---|---|---|
| `sparrow_keep_blanks` | `true` | Send photos in which the unit found nothing. |
| `sparrow_detection_threshold` | `1.01` | The unit's detection threshold. Above 1 it finds nothing, so it sends everything. |
| `sparrow_classification_enabled` | `false` | Let the unit name the species. AddaxAI Connect classifies anyway. |

A threshold below 1, with `sparrow_keep_blanks: false`, saves data on Starlink: only photos with a detection are sent. Two more settings live in `sparrow.env` on the unit itself. Set `DRAW_BOXES=false`, or the unit draws its boxes into the photos it sends. `ONLY_SAVE_ANIMALS=true` makes the unit ignore people and vehicles, so a photo with only those counts as empty. And a photo the unit sends with a person detection is dropped by the receiver, whatever your project's privacy settings are.

## Known issues

- No GPS. The photos have no location, so the camera needs its site set by hand, see [a camera without GPS](../sites-and-deployments.md#a-camera-without-gps).
- No health reports. The camera sends only photos, so battery, signal and SD card usage stay empty in its panel.
- A photo can arrive twice. When the unit's upload worked but the answer got lost, it sends the photo again, and it's stored twice.
- The camera name is typed by hand. A typo means the photos are rejected as an unknown camera. You find them in File management.
