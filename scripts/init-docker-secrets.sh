#!/bin/sh
# Create the Docker secrets used by docker-compose.yaml. Existing files are kept.
set -eu
dir="$(cd "$(dirname "$0")/.." && pwd)/deployments/docker/secrets"
mkdir -p "$dir"
chmod 700 "$dir"

create() {
  if [ -s "$dir/$1" ]; then
    echo "Keeping existing $1"
    return
  fi
  umask 077
  printf '%s' "$2" > "$dir/$1"
  echo "Created $dir/$1"
}

create postgres_password "$(openssl rand -hex 24)"
# Fernet keys are 32 random bytes, URL-safe base64 encoded.
create encryption_key "$(openssl rand -base64 32 | tr '+/' '-_')"
echo "Back up $dir/encryption_key: stored provider API keys cannot be decrypted without it."
