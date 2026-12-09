# Reverse proxy externe (NGINX / Traefik)

Si vous n’utilisez **pas** le service `caddy` du `docker-compose.yml`, exposez uniquement `api:8000` en interne et servez le build frontend (`frontend/dist`) depuis votre proxy existant.

## NGINX

```nginx
server {
    listen 443 ssl http2;
    server_name tva.example.com;

    # ssl_certificate / … ;
    # ssl_certificate_key / … ;

    root /var/www/tva-facile;
    index index.html;

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        client_max_body_size 40m;
    }

    location / {
        try_files $uri /index.html;
    }
}
```

Démarrez l’API sans Caddy :

```bash
docker compose up -d postgres redis api worker
# montez frontend/dist vers /var/www/tva-facile après npm run build
```

Dans `.env` : `CORS_ORIGINS=https://tva.example.com` et `APP_BASE_URL=https://tva.example.com`.

## Traefik

Labels d’exemple sur le service `api` :

```yaml
labels:
  - traefik.enable=true
  - traefik.http.routers.tva-api.rule=Host(`tva.example.com`) && PathPrefix(`/api`)
  - traefik.http.routers.tva-api.entrypoints=websecure
  - traefik.http.routers.tva-api.tls.certresolver=letsencrypt
  - traefik.http.services.tva-api.loadbalancer.server.port=8000
```

Servez le frontend via un autre router `PathPrefix(`/`)` pointant vers un conteneur `nginx:alpine` qui monte `frontend/dist`, ou via un file provider Traefik.

## Cookies de session

La session utilise un cookie `HttpOnly` `tva_session` en `SameSite=Lax`. En production HTTPS, `secure=true` est activé lorsque `APP_ENV=production`.
