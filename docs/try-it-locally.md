# Try it on your own computer

You can run the whole of AddaxAI Connect on a laptop, to see what it does before you rent a server. You upload a few photos, the AI finds and names the animals, and the results show in the web app. To only look around, the [live demo](https://demo.addaxai.com/login) is quicker.

!!! warning "For trying only"
    This setup has no HTTPS and its passwords are in a public file. Never put it on the internet and never store real data in it. A real server is set up with the [deployment guide](deployment.md).

No camera can send photos to this setup and it sends no email. Everything else works as on a server.

## What you need

- [Docker](https://docs.docker.com/get-started/get-docker/) with Docker Compose, on Linux, macOS or Windows with WSL
- 8 GB of memory for Docker and 50 GB of free disk space
- Git

## Start it

1.  **Get the code and the settings**

    ```bash
    git clone https://github.com/PetervanLunteren/AddaxAI-Connect.git
    cd AddaxAI-Connect
    cp .env.example .env
    ```

2.  **Make the database**

    ```bash
    bash scripts/update-database.sh
    ```

    This takes about ten minutes and ends with "Done!".

3.  **Start everything**

    ```bash
    docker compose up -d --build
    ```

    The first time takes about fifteen minutes, because Docker builds every part of the app. Then open [http://localhost:3000](http://localhost:3000). You see the login page.

4.  **Make your account**

    ```bash
    docker compose exec -e ADMIN_EMAIL=you@example.org api python /app/scripts/create_admin_invitation.py
    ```

    Any email address works, nothing is sent to it. Open the registration URL it prints, choose a password and sign in. You are now the server admin.

## Run your first photos

1.  **Create a project.** Click Add project, give it a name and pick the species model Western USA. It fits the example photos below.

2.  **Get example photos.** These six are from the open [Idaho Camera Traps](https://lila.science/datasets/idaho-camera-traps/) dataset:

    ```bash
    mkdir ~/example-photos
    for n in $(seq 336 341); do
      curl -o ~/example-photos/$n.jpg https://storage.googleapis.com/public-datasets-lila/idaho-camera-traps/public/loc_0076/loc_0076_im_000$n.jpg
    done
    ```

    Your own camera trap photos work too, as long as they are JPEG files of one camera that still carry their date.

3.  **Upload them.** Open the project, go to Admin tools, Bulk upload, and drop the `example-photos` folder in the window. Click New site to say where the photos were taken, then click Upload. The steps are explained in [upload an SD card](upload-sd-card.md).

4.  **See the result.** The upload shows "Analysing" for a few minutes, because the app downloads the species model first. When it says "Done", open the Images page.

## What you should see

The Images page shows three photos, each with a box around the animal and the label Wolf. Photos without an animal are left out until you ask for them. Choose Empty under Labels to see the other three.

| Photo | Label |
|---|---|
| `336.jpg` | Wolf |
| `337.jpg` | Wolf |
| `338.jpg` | Wolf |
| `339.jpg` | Empty |
| `340.jpg` | Empty |
| `341.jpg` | Empty |

In `339.jpg` the app does find something, but it is less than 50% sure that it is an animal, and that is the limit a new project starts with.

From here the [setup guide](setup-guide.md) explains the rest of the app.

## Stop and remove it

```bash
docker compose down
```

This stops the app and keeps your data, and `docker compose up -d` starts it again. To remove everything, also delete the folders `data` and `models/detection` and `models/classification` inside `AddaxAI-Connect`.

## If something does not work

- `docker compose ps` shows which parts run. All of them should say "Up", except `addaxai-minio-init`, which does its job at the start and then stops.
- The web app says "502 Bad Gateway" in the first seconds after a start. Wait a moment and reload.
- `docker compose logs detection --tail 50` shows what one part is doing. Replace `detection` with the part you want to see.
- Photos that stay "pending" for a long time usually mean Docker has too little memory. Give it 8 GB in the Docker settings.

Still stuck? Ask on the [forum](https://forum.addaxai.com/) or [open an issue](https://github.com/PetervanLunteren/AddaxAI-Connect/issues).
