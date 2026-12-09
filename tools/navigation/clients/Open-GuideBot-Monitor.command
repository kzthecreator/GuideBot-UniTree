#!/bin/bash
# Standalone macOS launcher. Uses SSH config alias unitree by default.
set -euo pipefail
ssh_host=unitree
remote_repo=GuideBot-UniTree
remote_port=0
local_port=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) ssh_host="$2"; shift 2;;
    --repo) remote_repo="$2"; shift 2;;
    --port) remote_port="$2"; shift 2;;
    --local-port) local_port="$2"; shift 2;;
    --help|-h) echo '双击即可。可选：--host unitree --repo GuideBot-UniTree --port 0 --local-port 0'; exit 0;;
    *) echo "未知参数：$1" >&2; exit 2;;
  esac
done
[[ "$ssh_host" =~ ^[a-zA-Z0-9][a-zA-Z0-9._@-]*$ ]] || { echo '无效SSH别名' >&2; exit 2; }
[[ "$remote_port" =~ ^[0-9]+$ && "$local_port" =~ ^[0-9]+$ ]] || { echo '端口必须为数字' >&2; exit 2; }
quote() { local value; value="$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; printf "'%s'" "$value"; }
state_dir="${GUIDEBOT_MONITOR_CLIENT_STATE:-$HOME/.guidebot-monitor}/$ssh_host"
mkdir -p "$state_dir"; chmod 700 "$state_dir"
# macOS limits Unix socket paths to roughly 104 bytes; OpenSSH also appends
# a temporary suffix when creating a master. Keep this outside the long HOME.
socket_dir="/tmp/gbm-$(id -u)"
if [[ -L "$socket_dir" || ( -e "$socket_dir" && ( ! -d "$socket_dir" || ! -O "$socket_dir" ) ) ]]; then
  echo 'SSH socket目录不安全，请检查 /tmp/gbm-<用户UID>' >&2; exit 1
fi
mkdir -p "$socket_dir"; chmod 700 "$socket_dir"
socket_key="$(printf '%s' "$state_dir" | shasum -a 256 | cut -c 1-20)"
control="$socket_dir/$socket_key"
printf '%s\n' "$control" > "$state_dir/control-path"
chmod 600 "$state_dir/control-path"
master_running=0
if ssh -S "$control" -O check "$ssh_host" >/dev/null 2>&1; then
  master_running=1
else
  echo '连接机器人（如提示，请输入SSH密码）……'
  ssh -M -S "$control" -fNT -o ControlPersist=8h -o ServerAliveInterval=30 -o ServerAliveCountMax=3 "$ssh_host"
fi
command="bash -s -- $(quote "$remote_repo") $(quote "$remote_port")"
echo '准备导航与浏览器监控，不启动比赛任务……'
# Keep the heredoc outside $(...): macOS Bash 3.2 can misparse case patterns
# inside a heredoc nested in a command substitution.
remote_prepare() {
ssh -S "$control" -T "$ssh_host" "$command" <<'REMOTE'
set -eu
repo="$1"
case "$repo" in '~/'*) repo="$HOME/${repo#\~/}";; /*) ;; *) repo="$HOME/$repo";; esac
cd -- "$repo"
py=""
for candidate in "$HOME/.conda/envs/GuideBot/bin/python" "$HOME/miniconda3/envs/GuideBot/bin/python" "$HOME/anaconda3/envs/GuideBot/bin/python" /opt/conda/envs/GuideBot/bin/python; do
  if [ -x "$candidate" ]; then py="$candidate"; break; fi
done
if [ -z "$py" ]; then echo 'GuideBot Python environment not found.' >&2; exit 2; fi
exec "$py" tools/navigation/prepare_monitor.py --port "$2" --connection-info
REMOTE
}
response="$(remote_prepare)"
actual_port="$(printf '%s\n' "$response" | sed -n 's/^GUIDEBOT_PORT=//p' | tail -n 1)"
url="$(printf '%s\n' "$response" | sed -n 's/^GUIDEBOT_URL=//p' | tail -n 1)"
[[ "$actual_port" =~ ^[0-9]+$ && "$url" == "http://127.0.0.1:$actual_port/"* ]] || { echo '机器人未返回有效连接信息' >&2; exit 1; }
record="$state_dir/port-$actual_port"
if [[ "$local_port" == 0 && "$master_running" == 1 && -f "$record" ]]; then
  saved="$(cat "$record")"
  if [[ "$saved" =~ ^[0-9]+$ ]] && nc -z -w 1 127.0.0.1 "$saved" >/dev/null 2>&1; then local_port="$saved"; fi
fi
if [[ "$local_port" == 0 ]]; then
  local_port="$actual_port"
  for ((attempt=0; attempt<30; attempt++)); do
    if ! nc -z -w 1 127.0.0.1 "$local_port" >/dev/null 2>&1; then break; fi
    local_port=$((local_port+1))
  done
fi
if [[ ! -f "$record" || "$master_running" != 1 || "$(cat "$record")" != "$local_port" ]] || ! nc -z -w 1 127.0.0.1 "$local_port" >/dev/null 2>&1; then
  ssh -S "$control" -O forward -o ExitOnForwardFailure=yes -L "127.0.0.1:$local_port:127.0.0.1:$actual_port" "$ssh_host"
  printf '%s\n' "$local_port" > "$record"; chmod 600 "$record"
fi
url="http://127.0.0.1:$local_port/${url#http://127.0.0.1:$actual_port/}"
open "$url"
echo '浏览器监控已打开。保持SSH隧道运行；在VS Code机器人终端执行：'
echo '  conda activate GuideBot'
echo '  python main.py'
echo '本脚本不会设置初始point或启动机器人运动。'
