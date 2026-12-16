# Your own front end

You can use AddaxAI Connect only as the platform behind the scenes, and build your own front end on top of it. AddaxAI Connect then does the AI, the storage, the logins, the invitations and the security, and your team manages it all in the normal app. Your front end gets its data from the API of your server. It is for people with the project viewer role, and you need someone who can build a web app.

![An example of your own front end](https://github.com/user-attachments/assets/53b02154-9232-4d2c-8cc7-18c2115977d3){ .screenshot }

*Example. Photos from [Snapshot Enonkishu](https://lila.science/datasets/snapshot-enonkishu) ([licence](https://cdla.dev/permissive-1-0/)).*

## Build the app

Your app uses the same API as the normal app. You find all its routes at `https://<your_domain>/api/docs`. People log in with their AddaxAI Connect account, and the API only gives them their own projects.

There is no guarantee that the API stays the same. It can change with every release, so test your app before you [update your server](update-guide.md).

## Put it on your server

1. Create an `A` record for the second address, as you did for [your server](deployment.md).
2. Add the second address to the certificate of your server. Don't make a separate certificate, because the camera uploads could then get the wrong one.

    ```bash
    sudo certbot certonly --nginx --cert-name <your_domain> --expand \
      -d <your_domain> -d <second_domain>
    ```

3. Copy your app to `/var/www/my-app` on the server.
4. Save this as `/etc/nginx/sites-enabled/my-app.conf`, then run `sudo nginx -t && sudo systemctl reload nginx`.

    ```nginx
    server {
        listen 443 ssl;
        server_name <second_domain>;
        ssl_certificate /etc/letsencrypt/live/<your_domain>/fullchain.pem;
        ssl_certificate_key /etc/letsencrypt/live/<your_domain>/privkey.pem;

        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        root /var/www/my-app;
        location / {
            try_files $uri /index.html;
        }
        location ~ ^/(api|users)/ {
            limit_req zone=api_limit burst=50 nodelay;
            proxy_pass http://127.0.0.1:8000;
        }
        location /auth/ {
            limit_req zone=auth_limit burst=5 nodelay;
            proxy_pass http://127.0.0.1:8000;
        }
    }
    ```

## Let the emails link to your app

Set `viewer_app_url` in your `host_vars` file to `"https://<second_domain>"` and run the playbook with `--tags sync-config`. Then run `docker compose up -d --force-recreate` on the server.

Invitation and project emails to a project viewer now link to your app, and a password email links to the app it was asked in. All other emails keep linking to the normal app. Your app needs the pages `/login`, `/register` and `/reset-password` for this. The last two get a `token` in the address, which your app sends to the API.
