# AddaxAI Connect

An open-source platform that automatically processes camera trap images with machine learning. It picks up images from your cameras, detects and classifies animals, and shows you everything in a web interface with maps, charts, and notifications. Fully self-hosted on a single server.

**Try the demo:** [demo.addaxai.com](https://demo.addaxai.com/login)

![AddaxAI Connect on desktop, tablet, and phone](https://github.com/user-attachments/assets/0dad03d3-d103-41b7-bed7-626dffd0ff16#only-light)
![AddaxAI Connect on desktop, tablet, and phone](https://github.com/user-attachments/assets/76e0415d-956c-4c5c-8d72-ed4bae09da6d#only-dark)

## Watch the intro

<iframe src="https://www.youtube.com/embed/ojZebmYLfrQ" title="AddaxAI Connect intro" style="width: 100%; aspect-ratio: 16 / 9; border: 0;" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen></iframe>

## Security and privacy

- [Privacy and data](privacy.md): what is stored, who can see it, how long it is kept, and what happens to photos of people
- [Security](security.md): how logins, camera uploads, the server and the backups are protected
- [Hosted service](hosted-service.md): where your data is and who runs the server, when Addax Data Science and Smart Parks host it for you

## Getting started

Want to see it work first? [Try it on your own computer](try-it-locally.md), without a server or a camera.

1. [Check camera compatibility](camera-requirements.md): a camera works when it can send its photos to your server over FTPS, or through a SPARROW unit, and each camera type needs a profile. See the list of supported cameras and how to add yours
2. [Deploy your server](deployment.md) with Ansible (about an hour)
3. [Set up your project](setup-guide.md): register, configure settings, add cameras, invite users
4. If you chose SpeciesNet, see the [SpeciesNet setup](speciesnet-setup.md) for the species labels every project needs

## Using the app

- [Sites and cameras](sites-and-deployments.md): how images are organised by place, and how camera moves are handled
- [Service](service.md): plan field work on your cameras and keep their service history
- [Theft watch](theft-watch.md): get a warning when a camera may be stolen or moved
- [Install as an app](install-as-app.md): put AddaxAI Connect on your phone or computer
- [Languages](translations.md): use the app in your language, and help improve the translations

## Integrations

- [EarthRanger](integrations/earthranger.md): send detections and camera alerts to an EarthRanger site as events on the ranger map
- [Sensing Clues](integrations/sensingclues.md): send detections and camera alerts to a Sensing Clues group as observations in the Cluey app

## Running your server

- [Operations and monitoring](operations.md): check service health, view logs, monitor the pipeline
- [Update guide](update-guide.md): safely update to new versions with backup and rollback
- [Testing an update](test-update.md): run an update against a copy of your production data first
- [Restore guide](restore-guide.md): rebuild a server from a backup when the old one is lost

## Developer

- [Architecture](architecture.md): technology stack, data flow, services, data storage, and user roles
- [Your own front end](own-front-end.md): build your own web app for project viewers on top of AddaxAI Connect

Questions? [Open an issue](https://github.com/PetervanLunteren/AddaxAI-Connect/issues) or email peter@addaxdatascience.com.
