#!/bin/sh
# Create the config folders and .env. Safe to run again: your answers and monitors are kept.
set -eu
cd "$(dirname "$0")"
umask 077
touch .env

value() { sed -n "s/^$1=//p" .env | tail -n 1 | sed "s/^'\(.*\)'\$/\1/"; }

save() { # name, value
    case $2 in *"'"*) echo "$1 cannot contain a single quote." >&2; exit 1 ;; esac
    sed "/^$1=/d" .env > .env.new
    printf "%s='%s'\n" "$1" "$2" >> .env.new
    cat .env.new > .env
    rm .env.new
}

ask() { # name, question, default
    old=$(value "$1")
    old=${old:-${3:-}}
    printf '%s%s: ' "$2" "${old:+ [$old]}"
    read -r answer || true
    answer=${answer:-$old}
}

ask_address() { # name, question
    ask "$1" "$2"
    answer=${answer%/}
    case $answer in
        '') ;;
        http://*|https://*) ;;
        *) answer=https://$answer ;;
    esac
}

ask_address EDITOR_URL "Editor address, such as status-edit.example.com"
[ -n "$answer" ] || { echo "The editor needs an address." >&2; exit 1; }
save EDITOR_URL "$answer"
editor=$answer
[ -n "$(value EDITOR_PASSWORD)" ] || save EDITOR_PASSWORD "$(LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 24)"

ask_address AUTHENTIK_URL "Authentik address, such as auth.example.com (Enter to skip)"
authentik=$answer
if [ -n "$authentik" ]; then
    ask AUTHENTIK_SLUG "Slug of the application in Authentik" status
    slug=$answer
    ask_address PRIVATE_URL "Private dashboard address, such as status-private.example.com"
    [ -n "$answer" ] || { echo "Authentik needs the private dashboard's address." >&2; exit 1; }
    private=$answer
    cat <<TEXT

In Authentik, create an application with the slug "$slug" and an OAuth2/OpenID provider:
  Client type:   confidential
  Grant type:    authorization code
  Signing key:   any, such as the self-signed certificate
  Redirect URIs: $editor/callback
                 $private/authorization-code/callback
Then bind the people or group you want to allow. Otherwise every Authentik user gets in.

TEXT
    ask OIDC_CLIENT_ID "Client ID"
    client_id=$answer
    old=$(value OIDC_CLIENT_SECRET)
    printf 'Client secret (hidden%s): ' "${old:+, Enter to keep}"
    if [ -t 0 ]; then
        trap 'stty echo; exit 1' INT TERM
        stty -echo
    fi
    read -r secret || true
    [ ! -t 0 ] || stty echo
    echo
    secret=${secret:-$old}
    if [ -z "$client_id" ] || [ -z "$secret" ]; then
        echo "Authentik needs both a client ID and a secret. Run this again when you have them." >&2
        exit 1
    fi
    save PRIVATE_URL "$private"
    save AUTHENTIK_URL "$authentik"
    save AUTHENTIK_SLUG "$slug"
    save OIDC_CLIENT_ID "$client_id"
    save OIDC_CLIENT_SECRET "$secret"
fi

umask 022
mkdir -p public-config/endpoints private-config backups
# Before the editor existed, public monitors were one level up.
if [ -f public-config/apps.yml ] && [ ! -f public-config/endpoints/apps.yml ]; then
    mv public-config/apps.yml public-config/endpoints/
fi
[ -n "$(find public-config -name '*.y*ml')" ] || cp -R config-example/public/. public-config/
[ -n "$(find private-config -name '*.y*ml')" ] || cp -R config-example/private/. private-config/
for folder in public-config private-config; do
    grep -rqiE "name: *[\"']?edit[\"']? *\$" "$folder" || cp config-example/editor-button.yml "$folder/"
done
if [ -n "$(value AUTHENTIK_URL)" ] && ! grep -rq '^security:' private-config; then
    cp config-example/authentik.yml private-config/
fi
# login-button.yml also has the old example's custom-css, and Gatus refuses to start if it is set twice.
old_css="^ *custom-css: *[\"']#social { display: none; }[\"'] *\$"
if [ -n "$(value AUTHENTIK_URL)" ]; then
    grep -rl "$old_css" private-config | while read -r file; do
        sed "/$old_css/d" "$file" > .css.new
        cat .css.new > "$file"
        rm .css.new
    done
fi
if [ -n "$(value AUTHENTIK_URL)" ] && ! grep -rqE '^ *["'"'"']?custom-css' private-config; then
    cp config-example/login-button.yml private-config/
fi

# The editor runs as this user, never as root.
if [ "$(id -u)" = 0 ]; then
    save EDITOR_UID "$(value EDITOR_UID | grep . || echo 1000)"
    save EDITOR_GID "$(value EDITOR_GID | grep . || echo 1000)"
    chown -R "$(value EDITOR_UID):$(value EDITOR_GID)" public-config private-config backups
else
    save EDITOR_UID "$(id -u)"
    save EDITOR_GID "$(id -g)"
fi

echo
echo "Done. The editor's admin password is EDITOR_PASSWORD in .env."
echo "Start everything with: docker compose up -d --build"
