#!/bin/bash
# configure-wifi-always-on.sh — Disable Wi-Fi power saving for the active wireless profile.
# Dry-run by default (no root, no writes). Use --apply to write changes (requires root).
# Use --rollback to restore backup. Detects NetworkManager backend only.
# No package installs, no Wi-Fi restart, no SSH disruption.

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/kadius/wifi-always-on}"
DRY_RUN=1
ROLLBACK=0
VERBOSE=0

usage() {
    cat <<EOF
Usage: sudo $0 [--dry-run|--apply|--rollback] [--verbose]

  --dry-run    (default) Show what would be done, make no changes (no root needed)
  --apply      Write changes to disable Wi-Fi power saving (requires root)
  --rollback   Restore the most recent backup (requires root)
  --verbose    Show detailed diagnostics (to stderr)

Backups stored in: $BACKUP_DIR (root only, mode 0600)
Env: BACKUP_DIR overrides default backup location
EOF
    exit 2
}

log() { echo "[$(date -u +%H:%M:%S)] $*"; }
vlog() { ((VERBOSE)) && log "$*" >&2 || true; }
die() { log "ERROR: $*" >&2; exit 1; }

# Parse args
while (($#)); do
    case "$1" in
        --dry-run) DRY_RUN=1; ROLLBACK=0; shift ;;
        --apply) DRY_RUN=0; ROLLBACK=0; shift ;;
        --rollback) DRY_RUN=0; ROLLBACK=1; shift ;;
        --verbose) VERBOSE=1; shift ;;
        *) usage ;;
    esac
done

# --- Detect active wireless interface ---
detect_interface() {
    local iface=""
    local sys_net="${SYS_NET:-/sys/class/net}"
    for i in "$sys_net"/*/wireless; do
        [[ -e "$i" ]] || continue
        local name=$(basename "$(dirname "$i")")
        local carrier=$(cat "$sys_net/$name/carrier" 2>/dev/null || echo 0)
        local operstate=$(cat "$sys_net/$name/operstate" 2>/dev/null || echo down)
        vlog "Interface $name: carrier=$carrier operstate=$operstate"
        if [[ "$carrier" == "1" ]] || [[ "$operstate" == "up" ]]; then
            iface="$name"
            break
        elif [[ -z "$iface" && "$carrier" == "0" ]]; then
            iface="$name"
        fi
    done
    echo "$iface"
}

# --- Validate UUID format ---
validate_uuid() {
    local uuid="$1"
    [[ "$uuid" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]
}

# --- Detect NetworkManager backend (active + managing device) ---
detect_nm() {
    if ! systemctl is-active --quiet NetworkManager 2>/dev/null; then
        return 1
    fi
    if ! command -v nmcli >/dev/null 2>&1; then
        return 1
    fi
    echo "NetworkManager"
    return 0
}

# --- Get active NetworkManager connection UUID for interface ---
get_nm_connection_uuid() {
    local iface="$1"
    local uuid
    uuid=$(nmcli -t -f UUID,DEVICE connection show --active 2>/dev/null | awk -F: -v iface="$iface" '$2 == iface {print $1; exit}')
    validate_uuid "$uuid" || { echo ""; return 1; }
    echo "$uuid"
}

# --- Parse powersave value from nmcli output (e.g., "0 (default)" -> "0") ---
parse_powersave() {
    local raw="$1"
    [[ -n "$raw" ]] || { echo ""; return 1; }
    # Extract first digit 0-3 only if it's a standalone digit (not part of larger number)
    echo "$raw" | grep -oE '(^|[^0-9])[0-3]([^0-9]|$)' | grep -oE '[0-3]' | head -1 || { echo ""; return 1; }
}

# --- Get current powersave value for connection UUID ---
get_nm_powersave() {
    local uuid="$1"
    local raw
    raw=$(nmcli -t -f 802-11-wireless.powersave connection show "$uuid" 2>/dev/null | cut -d: -f2)
    parse_powersave "$raw"
}

# --- Backup: save UUID + previous powersave value (only if backup doesn't exist) ---
backup_nm_connection() {
    local uuid="$1"
    local powersave="$2"
    local backup_file="$BACKUP_DIR/$uuid.powersave"

    # Only create backup if it doesn't exist (preserve original value)
    if [[ -f "$backup_file" ]]; then
        vlog "Backup already exists for $uuid, preserving original"
        return 0
    fi

    if ((DRY_RUN)); then
        vlog "[DRY-RUN] Would create backup: $backup_file with $uuid:$powersave"
        return 0
    fi

    mkdir -p "$BACKUP_DIR"
    chmod 700 "$BACKUP_DIR"

    # umask 077 ensures file created as 0600
    (umask 077 && printf '%s:%s\n' "$uuid" "$powersave" > "$backup_file")
    vlog "Backed up UUID $uuid powersave=$powersave to $backup_file"
    return 0
}

# --- Restore: read UUID + powersave from backup and apply ---
restore_nm_connection() {
    local backup_file="$1"
    [[ -f "$backup_file" ]] || return 1
    local line
    line=$(cat "$backup_file")
    local uuid="${line%%:*}"
    local powersave="${line##*:}"
    [[ -n "$uuid" && -n "$powersave" ]] || return 1
    validate_uuid "$uuid" || return 1
    [[ "$powersave" =~ ^[0-3]$ ]] || return 1

    if ((DRY_RUN)); then
        vlog "[DRY-RUN] Would restore UUID $uuid powersave=$powersave"
        return 0
    fi

    nmcli connection modify "$uuid" 802-11-wireless.powersave "$powersave" 2>/dev/null
    local ret=$?
    if ((ret == 0)); then
        vlog "Restored UUID $uuid powersave=$powersave"
    else
        log "ERROR: Failed to restore UUID $uuid powersave=$powersave (nmcli exit $ret)" >&2
    fi
    return $ret
}

# --- Disable powersave for NetworkManager connection UUID ---
disable_nm_powersave() {
    local uuid="$1"
    local iface="$2"

    vlog "Disabling powersave for NM connection UUID $uuid on $iface"

    if ((DRY_RUN)); then
        log "[DRY-RUN] Would run: nmcli connection modify \"$uuid\" 802-11-wireless.powersave 2"
        return 0
    fi

    nmcli connection modify "$uuid" 802-11-wireless.powersave 2
    local ret=$?
    if ((ret == 0)); then
        log "Disabled Wi-Fi power saving for connection UUID $uuid (interface $iface)"
        log "Change takes effect on next reconnection. No Wi-Fi restart performed."
    else
        log "ERROR: Failed to disable powersave for UUID $uuid (nmcli exit $ret)" >&2
    fi
    return $ret
}

# --- Rollback function ---
do_rollback() {
    log "Rolling back Wi-Fi power save changes..."
    local count=0
    local failed=0
    for backup in "$BACKUP_DIR"/*.powersave; do
        [[ -f "$backup" ]] || continue
        if restore_nm_connection "$backup"; then
            count=$((count + 1))
        else
            failed=$((failed + 1))
        fi
    done
    if ((count > 0)); then
        log "Restored $count NetworkManager connection(s)"
    else
        log "No backups found in $BACKUP_DIR"
    fi
    if ((failed > 0)); then
        log "WARNING: $failed connection(s) failed to restore" >&2
        return 1
    fi
    return 0
}

# --- Main ---
main() {
    log "Wi-Fi Always-On Configuration Tool"
    log "Mode: dry-run=$DRY_RUN apply=$((!DRY_RUN && !ROLLBACK)) rollback=$ROLLBACK"

    if ((ROLLBACK)); then
        ((EUID == 0)) || die "Rollback requires root (backup files are root-only)"
        do_rollback
        exit $?
    fi

    local iface=$(detect_interface)
    [[ -n "$iface" ]] || die "No wireless interface found in /sys/class/net"

    log "Active wireless interface: $iface"

    local backend=""
    if backend=$(detect_nm); then
        log "Backend: NetworkManager (active + managing device)"
        local uuid=$(get_nm_connection_uuid "$iface")
        [[ -n "$uuid" ]] || die "No active NetworkManager connection found for interface $iface"
        log "Active connection UUID: $uuid"

        local current_powersave
        current_powersave=$(get_nm_powersave "$uuid") || die "Failed to read current powersave value"
        log "Current powersave value: $current_powersave"

        if ((DRY_RUN)); then
            log "Creating backup (simulated)..."
            log "[DRY-RUN] Would save: $uuid:$current_powersave"
            disable_nm_powersave "$uuid" "$iface"
        else
            ((EUID == 0)) || die "Apply requires root"
            log "Creating backup..."
            backup_nm_connection "$uuid" "$current_powersave"
            disable_nm_powersave "$uuid" "$iface"
        fi

    else
        log "Backend: not NetworkManager (or device not managed by NM)"
        log ""
        log "This script only supports NetworkManager with actively managed device."
        log "Checked: systemctl is-active NetworkManager, nmcli availability, device managed by NM."
        log ""
        log "If using wpa_supplicant, systemd-networkd, iwd, or static config:"
        log "  - Power saving is controlled via driver module parameters or daemon config"
        log "  - This script refuses to guess or apply unsafe changes"
        log ""
        log "REFUSING to apply changes — unsupported backend."
        exit 1
    fi

    if ((DRY_RUN)); then
        log ""
        log "DRY-RUN complete. No changes made. No root required."
        log "Run with --apply (as root) to disable Wi-Fi power saving for the active profile."
        log "Run with --rollback (as root) to restore previous settings."
    else
        log ""
        log "APPLY complete. Backup stored in $BACKUP_DIR (root-only, mode 0600)"
        log "Run with --rollback (as root) to restore previous settings."
    fi
}

main "$@"