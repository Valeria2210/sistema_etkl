#!/bin/sh
set -eu

docker run --rm --name elite360-certbot-renew \
  -v /etc/letsencrypt:/etc/letsencrypt \
  -v /var/lib/letsencrypt:/var/www/certbot \
  certbot/certbot:v5.4.0 renew --quiet

docker exec erh-web-prod nginx -t
docker exec erh-web-prod nginx -s reload
