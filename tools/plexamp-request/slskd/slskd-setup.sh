#!/bin/bash
# slskd for plexamp-request stand-ins: secrets generated here, kept only in slskd.yml + apikey (chmod 600), never printed
set -e
D="/mnt/user/System Backups/Mac/plexamp-request/slskd"
mkdir -p "$D/downloads" "$D/incomplete"
if [ ! -f "$D/slskd.yml" ]; then
  rnd() { tr -dc "$1" </dev/urandom | head -c "$2"; }
  U="px$(rnd a-z0-9 10)"; PW="$(rnd A-Za-z0-9 24)"; WP="$(rnd A-Za-z0-9 24)"; K="$(rnd A-Za-z0-9 40)"
  umask 077
  cat > "$D/slskd.yml" <<YML
remote_configuration: false
directories:
  downloads: /app/downloads
  incomplete: /app/incomplete
shares:
  directories: []
feature:
  openApi: true
web:
  port: 5030
  authentication:
    disabled: false
    username: admin
    password: $WP
    api_keys:
      plexamp:
        key: $K
        role: readwrite
        cidr: 127.0.0.1/32,172.16.0.0/12,::1/128
soulseek:
  username: $U
  password: $PW
  description: ""
  listen_port: 50300
YML
  printf %s "$K" > "$D/apikey"
fi
chmod 600 "$D/slskd.yml" "$D/apikey"
chown -R 99:100 "$D"
echo "files: $(ls "$D" | tr '\n' ' ')"
