#!/bin/sh
set -u

app_root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd) || exit 1
origin=http://127.0.0.1:8767
expected_build=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$app_root/../Info.plist") || exit 1

show_error() {
    /usr/bin/osascript - "$1" <<'APPLESCRIPT'
on run argv
    display alert "SM6YEC RadioDesk" message (item 1 of argv) as critical
end run
APPLESCRIPT
}

spotter_running() {
    response=$(/usr/bin/curl --noproxy '*' --silent --fail --max-time 1 "$origin/api/health") || return 1
    case "$response" in
        '{"app": "SM6YEC RadioDesk"}'|'{"app": "SM6YEC POTA Spotter"}') return 0 ;;
        *) return 1 ;;
    esac
}

app_ready() {
    spotter_running || return 1
    active_build=$(/usr/bin/curl --noproxy '*' --silent --fail --max-time 1 "$origin/api/version") || return 1
    [ "$active_build" = "$expected_build" ]
}

if spotter_running; then
    if app_ready; then
        exec /usr/bin/open "$origin"
    fi
    show_error "RadioDesk or the earlier Spotter is already running. Use its Quit button in the browser, then reopen RadioDesk to start this version."
    exit 1
fi

python=""
for candidate in /opt/homebrew/bin/python3 /usr/local/bin/python3 \
    "$HOME/.local/bin/python3" "$(command -v python3 || true)" /usr/bin/python3; do
    if [ -x "$candidate" ] && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
        python=$candidate
        break
    fi
done
if [ -z "$python" ]; then
    show_error "Python 3.9 or later is required. Install Python from python.org, then open SM6YEC RadioDesk again."
    exit 1
fi
log_dir="$HOME/Library/Logs"
if ! mkdir -p "$log_dir"; then
    show_error "Could not create the SM6YEC RadioDesk startup log."
    exit 1
fi
log_path="$log_dir/SM6YEC-RadioDesk.log"
nohup "$python" -B "$app_root/spotter.py" --no-browser </dev/null >"$log_path" 2>&1 &
server_pid=$!
attempt=0
while [ "$attempt" -lt 30 ]; do
    if app_ready; then
        exec /usr/bin/open "$origin"
    fi
    if ! kill -0 "$server_pid" 2>/dev/null; then
        break
    fi
    sleep 0.2
    attempt=$((attempt + 1))
done

show_error "SM6YEC RadioDesk could not start. If the old Terminal version is running, quit it with Ctrl+C and try again. Startup details are in $log_path."
exit 1
