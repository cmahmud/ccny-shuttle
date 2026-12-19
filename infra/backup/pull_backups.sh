#!/bin/bash
set -euo pipefail
umask 077
export LC_ALL=C
root="$HOME/CCNY Shuttle Backups"
mkdir -p "$root"
exec >>"$root/pull.log" 2>&1
echo "$(date -u) starting"
work=$(mktemp -d "$root/.pull.XXXXXXXX")
trap 'result=$?; rm -rf "$work"; echo "$(date -u) exit $result"' EXIT

if [[ ${1:-} == --local ]]; then
    local_dir=${2:?missing fixture directory}
    (cd "$local_dir" && shasum -a 256 gps-*.sqlite3.gz eta-shadow-*.sqlite3.gz eta-evaluation-*.json) >"$work/list"
else
    # shellcheck disable=SC1091
    source "$HOME/.config/ccny-shuttle-backup.env"
    [[ $REMOTE_DIR =~ ^/[a-zA-Z0-9_./-]+$ ]]
    remote=(ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -i "$KEY" "$REMOTE_USER@$HOST")
    list="cd $REMOTE_DIR && sha256sum gps-*.sqlite3.gz eta-shadow-*.sqlite3.gz eta-evaluation-*.json"
    prefix=''
    if [[ ${REMOTE_SUDO:-} == 1 ]]; then
        prefix='sudo -n '
        list="${prefix}sh -c '$list'"
    fi
    "${remote[@]}" "$list" </dev/null >"$work/list"
fi

pattern='^((gps|eta-shadow)-[0-9]{8}T[0-9]{4}Z\.sqlite3\.gz|eta-evaluation-[0-9]{8}T[0-9]{4}Z\.json)$'
[[ -s $work/list ]]
while read -r digest file; do
    [[ $digest =~ ^[a-f0-9]{64}$ && $file =~ $pattern ]] || exit 1
    stamp=${file##*-}
    dir="$root/${stamp%%.*}"
    mkdir -p "$dir"
    if [[ -f $dir/$file ]] && (cd "$dir" && echo "$digest  $file" | shasum -a 256 -c - >/dev/null); then
        continue
    fi
    if [[ ${1:-} == --local ]]; then
        cp "$local_dir/$file" "$work/$file"
    else
        "${remote[@]}" "${prefix}cat '$REMOTE_DIR/$file'" </dev/null >"$work/$file"
    fi
    (cd "$work" && echo "$digest  $file" | shasum -a 256 -c -)
    mv "$work/$file" "$dir/$file"
done <"$work/list"

cd "$root"
dirs=()
for dir in ????????T????Z; do
    if [[ -d $dir && ! -L $dir && $dir =~ ^[0-9]{8}T[0-9]{4}Z$ ]]; then
        dirs+=("$dir")
    fi
done
for ((i=0; i<${#dirs[@]}-30; i++)); do
    stamp=${dirs[i]}
    rm -f "$stamp/gps-$stamp.sqlite3.gz" "$stamp/eta-shadow-$stamp.sqlite3.gz" "$stamp/eta-evaluation-$stamp.json"
    rmdir "$stamp"
done
