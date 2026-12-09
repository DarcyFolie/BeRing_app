#!/bin/sh
# Relit les certificats renouvelés par `portail-certbot` (repris de Bhoa,
# nginx/docker-entrypoint.d/) : Nginx ne relit un certificat qu'au rechargement.
(
    while :; do
        sleep 6h
        nginx -s reload 2>/dev/null || true
    done
) &
