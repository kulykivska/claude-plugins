#!/bin/bash
# mac-inventory: read-only report of what runs in the background on this Mac and how its network is set up.
# Usage: mac-inventory.sh [--problems]   (--problems prints only the flagged lines)
set -u

REGISTRY="${MAC_REGISTRY:-$HOME/.config/mac-registry.md}"
BIN_DIRS="${MAC_INVENTORY_BIN_DIRS:-$HOME/.local/bin}"
CRASH_RUNS="${MAC_INVENTORY_CRASH_RUNS:-50}"
ONLY_PROBLEMS=0
[ "${1:-}" = "--problems" ] && ONLY_PROBLEMS=1

UID_NUM=$(id -u)
PROBLEMS=()
REGISTERED=()
UNREGISTERED=()

say() { [ "$ONLY_PROBLEMS" -eq 1 ] || printf '%s\n' "$*"; }
flag() { PROBLEMS+=("$*"); say "  !! $*"; }
section() { say ""; say "== $*"; }

# Registry items are the first column of markdown table rows, in backticks.
if [ -f "$REGISTRY" ]; then
  while IFS= read -r item; do REGISTERED+=("$item"); done < <(
    grep -E '^\|[[:space:]]*`[^`]+`' "$REGISTRY" | sed -E 's/^\|[[:space:]]*`([^`]+)`.*/\1/')
fi
is_registered() {
  local x
  for x in "${REGISTERED[@]+"${REGISTERED[@]}"}"; do [ "$x" = "$1" ] && return 0; done
  return 1
}
SEEN=()

section "Disk"
df -h / /System/Volumes/Data 2>/dev/null | awk 'NR>1{print $NF, $4 " free of " $2, "(" $5 " used)"}' | sort -u |
  while read -r line; do say "  $line"; done
FREE_GB=$(df -g /System/Volumes/Data 2>/dev/null | awk 'NR==2{print $4}')
[ -n "$FREE_GB" ] && [ "$FREE_GB" -lt 10 ] && flag "disk: only ${FREE_GB} GB free; macOS settings and sync break when the disk is nearly full"

launchd_report() {
  local dir="$1" domain="$2" check_registry="$3" plist label prog st pid ex runs keep info
  [ -d "$dir" ] || return 0
  for plist in "$dir"/*.plist; do
    [ -e "$plist" ] || continue
    label=$(/usr/libexec/PlistBuddy -c 'Print :Label' "$plist" 2>/dev/null) || label=$(basename "$plist" .plist)
    case "$label" in com.apple.*) continue;; esac
    prog=$(/usr/libexec/PlistBuddy -c 'Print :Program' "$plist" 2>/dev/null ||
      /usr/libexec/PlistBuddy -c 'Print :ProgramArguments' "$plist" 2>/dev/null | sed -n '2,3p' | tr -s ' \n' ' ')
    keep=$(/usr/libexec/PlistBuddy -c 'Print :KeepAlive' "$plist" 2>/dev/null)
    info=$(launchctl print "$domain/$label" 2>/dev/null)
    if [ -z "$info" ]; then
      st="not loaded"; pid=""; ex=""; runs=""
    else
      pid=$(awk '/^\tpid = /{print $3; exit}' <<<"$info")
      ex=$(awk -F' = ' '/^\tlast exit code = /{print $2; exit}' <<<"$info")
      runs=$(awk '/^\truns = /{print $3; exit}' <<<"$info")
      st=$([ -n "$pid" ] && echo "running pid $pid" || echo "loaded, idle")
    fi
    say "  $label  [$st${runs:+, runs $runs}${ex:+, last exit $ex}]"
    say "      $(echo "$prog" | sed "s|$HOME|~|g" | cut -c1-110)"
    if [ -n "$ex" ] && [ "$ex" != "0" ] && [ "$ex" != "(never exited)" ]; then
      if [ -n "$keep" ] && [ "${runs:-0}" -ge "$CRASH_RUNS" ]; then
        flag "$label: crash loop, restarted $runs times, last exit $ex (KeepAlive)"
      else
        flag "$label: last run failed with exit $ex"
      fi
    fi
    if [ "$check_registry" = 1 ]; then
      SEEN+=("$label")
      is_registered "$label" || UNREGISTERED+=("$label")
    fi
  done
}

section "launchd: your agents (~/Library/LaunchAgents)"
launchd_report "$HOME/Library/LaunchAgents" "gui/$UID_NUM" 1
section "launchd: third-party agents (/Library/LaunchAgents)"
launchd_report /Library/LaunchAgents "gui/$UID_NUM" 0
section "launchd: third-party daemons (/Library/LaunchDaemons, status needs sudo)"
for plist in /Library/LaunchDaemons/*.plist; do
  [ -e "$plist" ] || continue
  label=$(basename "$plist" .plist)
  running=$(pgrep -f "$label" >/dev/null 2>&1 && echo " [process running]" || true)
  say "  $label$running"
done

section "Homebrew services"
if command -v brew >/dev/null 2>&1; then
  while read -r name status rest; do
    say "  $name: $status"
    [ "$status" = "error" ] && flag "brew service $name: error"
  done < <(brew services list 2>/dev/null | awk 'NR>1')
else
  say "  (brew not installed)"
fi

section "cron"
CRON=$(crontab -l 2>/dev/null | grep -vE '^\s*(#|$)')
if [ -n "$CRON" ]; then
  while IFS= read -r line; do say "  $line"; done <<<"$CRON"
else
  say "  (none)"
fi

section "Network extensions and VPNs"
while IFS= read -r line; do
  say "  $line"
  case "$line" in *"waiting for user"*) flag "system extension waiting for approval: $line";; esac
done < <(systemextensionsctl list 2>/dev/null | grep -E '^[[:space:]]*\*' | sed -E 's/^[[:space:]]*//')
scutil --nc list 2>/dev/null | awk 'NR>1' | while IFS= read -r line; do say "  $line"; done
say "  utun interfaces: $(ifconfig -l | tr ' ' '\n' | grep -c '^utun')"

section "Network settings"
WIFI_IF=$(networksetup -listallhardwareports 2>/dev/null | awk '/Wi-Fi/{getline; print $2; exit}')
DEF_IF=$(route -n get default 2>/dev/null | awk '/interface/{print $2}')
DEF_GW=$(route -n get default 2>/dev/null | awk '/gateway/{print $2}')
say "  default route: ${DEF_GW:-none} via ${DEF_IF:-none}"
if [ -n "$WIFI_IF" ]; then
  CFG=$(networksetup -getinfo Wi-Fi 2>/dev/null | head -1)
  say "  Wi-Fi ($WIFI_IF): $CFG"
  [ "$CFG" = "Manual Configuration" ] && flag "Wi-Fi uses a manual (static) IP; it only works on the one network it was set for"
  DNS_SET=$(networksetup -getdnsservers Wi-Fi 2>/dev/null)
  case "$DNS_SET" in "There aren't any"*) say "  Wi-Fi DNS: from the network (DHCP)";;
    *) say "  Wi-Fi DNS: set by hand: $(echo "$DNS_SET" | tr '\n' ' ')";; esac
  MTU=$(networksetup -getMTU Wi-Fi 2>/dev/null | sed -E 's/.*Current Setting: ([0-9]+).*/\1/')
  say "  Wi-Fi MTU: ${MTU:-?}"
  [ -n "$MTU" ] && [ "$MTU" != "1500" ] && { is_registered "wifi-mtu" ||
    flag "Wi-Fi MTU is $MTU, not the default 1500, and the registry has no wifi-mtu entry"; }
fi
PROXY=$(scutil --proxy 2>/dev/null | awk '/Enable : 1/{print $1}' | tr '\n' ' ')
if [ -n "$PROXY" ]; then
  flag "system proxy enabled: $PROXY"
else
  say "  system proxy: off"
fi

section "Biggest uploaders right now"
nettop -P -L1 -x -J bytes_out 2>/dev/null | awk -F, 'NR>1 && $2>0' | sort -t, -k2 -rn | head -5 |
  awk -F, '{printf "  %-40s %8.1f MB sent\n", $1, $2/1048576}' | while IFS= read -r l; do say "$l"; done

section "Your scripts ($BIN_DIRS)"
IFS=':' read -r -a DIRS <<<"$BIN_DIRS"
for d in "${DIRS[@]}"; do
  [ -d "$d" ] || continue
  for f in "$d"/*; do
    [ -f "$f" ] || continue
    say "  $(basename "$f")  (changed $(stat -f '%Sm' -t '%Y-%m-%d' "$f"))"
  done
done

if [ -f "$REGISTRY" ]; then
  section "Registry entries with no matching agent"
  for item in "${REGISTERED[@]+"${REGISTERED[@]}"}"; do
    case "$item" in *.*) ;; *) continue;; esac
    found=0
    for s in "${SEEN[@]+"${SEEN[@]}"}"; do [ "$s" = "$item" ] && found=1 && break; done
    [ "$found" -eq 0 ] && [ ! -e "$HOME/Library/LaunchAgents/$item.plist" ] && say "  $item (registered, no plist; fine if it was removed on purpose)"
  done
else
  say ""
  say "No registry at $REGISTRY. Create one to record why each agent and setting exists."
fi

echo ""
if [ "${#UNREGISTERED[@]}" -gt 0 ]; then
  echo "Not in the registry yet (${#UNREGISTERED[@]}): ${UNREGISTERED[*]}"
fi
if [ "${#PROBLEMS[@]}" -eq 0 ]; then
  echo "No problems found."
else
  echo "${#PROBLEMS[@]} problem(s):"
  printf '  - %s\n' "${PROBLEMS[@]}"
fi
