#!/bin/bash
set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${NANSHAN_PROJECT_ROOT:-$SCRIPT_DIR}"
[ -f "${PROJECT_ROOT}/.env" ] && set -a && . "${PROJECT_ROOT}/.env" && set +a

PYTHON="${NANSHAN_PYTHON:-python3}"
FRPC="${FRPC_BIN:-frpc}"
FRPC_CONF="${FRPC_CONF:-}"
PG_ISREADY="${PG_ISREADY_BIN:-pg_isready}"
CHECK_INTERVAL="${WATCHDOG_CHECK_INTERVAL:-10}"
EXTERNAL_CHECK_INTERVAL="${WATCHDOG_EXTERNAL_CHECK_INTERVAL:-300}"
LOG_DIR="${NANSHAN_LOG_DIR:-${PROJECT_ROOT}/logs}"
PID_DIR="${NANSHAN_PID_DIR:-${PROJECT_ROOT}/.pids}"
mkdir -p "$LOG_DIR" "$PID_DIR"

MAIN_PORT="${PORT:-8787}"
AI_AGENT_PORT="${AI_AGENT_PORT:-8001}"
PG_HOST="${DB_HOST:-127.0.0.1}"
PG_PORT="${DB_PORT:-5432}"
REDIS_ENABLED="${REDIS_ENABLED:-false}"
REDIS_URL="${REDIS_URL:-redis://127.0.0.1:6379/0}"
MAX_RESTARTS_PER_WINDOW="${WATCHDOG_MAX_RESTARTS:-5}"
RESTART_WINDOW_SECONDS="${WATCHDOG_RESTART_WINDOW:-300}"
BASE_BACKOFF_SECONDS="${WATCHDOG_BASE_BACKOFF:-2}"
MAX_BACKOFF_SECONDS="${WATCHDOG_MAX_BACKOFF:-60}"

# 统一服务清单：name|port|workdir|cmd|health_type|cmd_marker
# health_type: pg（pg_isready 只告警不强杀）| http（/health/live 存活探针）| worker（无监听端口，以 PID+命令行归属为准）
# 仅管理南山科转通自身服务，禁止按端口号批量终止未知进程。
SERVICES="postgres|${PG_PORT}|/|pg_check|pg|postgres
tech-transfer-api|${MAIN_PORT}|${PROJECT_ROOT}/tech-transfer-service|$PYTHON -m uvicorn app:app --host 127.0.0.1 --port ${MAIN_PORT}|http|uvicorn app:app
ai-agent|${AI_AGENT_PORT}|${PROJECT_ROOT}/nanshan-ai-agent|$PYTHON -m uvicorn app.main:app --host 127.0.0.1 --port ${AI_AGENT_PORT}|http|uvicorn app.main:app
ai-chat-worker|-|${PROJECT_ROOT}/tech-transfer-service|$PYTHON tools/run_ai_chat_worker.py|worker|run_ai_chat_worker.py
ai-evaluation-worker|-|${PROJECT_ROOT}/tech-transfer-service|$PYTHON tools/run_ai_worker.py|worker|run_ai_worker.py"

# 外部接口列表：可通过环境变量 EXTERNAL_SERVICES 注入
EXTERNAL_SERVICES="${EXTERNAL_SERVICES:-}"

# 获取进程启动时间与命令行（用于识别 PID 重用，避免误杀无关进程）
process_lstart() {
    ps -p "$1" -o lstart= 2>/dev/null | xargs || true
}

process_cmdline() {
    ps -p "$1" -o command= 2>/dev/null || true
}

is_managed_pid_alive() {
    local name=$1 cmd_marker=$2
    local pid_file="${PID_DIR}/${name}.pid"
    local meta_file="${PID_DIR}/${name}.meta"
    [[ -f "$pid_file" ]] || return 1
    local pid
    pid=$(cat "$pid_file" 2>/dev/null || true)
    [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null || return 1

    if [[ -f "$meta_file" ]]; then
        local saved_start saved_marker actual_start actual_cmd
        saved_start=$(grep '^start_time=' "$meta_file" 2>/dev/null | head -n 1 | cut -d= -f2- || true)
        saved_marker=$(grep '^cmd_marker=' "$meta_file" 2>/dev/null | head -n 1 | cut -d= -f2- || true)
        actual_start=$(process_lstart "$pid")
        actual_cmd=$(process_cmdline "$pid")
        if [[ -n "$saved_start" && -n "$actual_start" && "$saved_start" != "$actual_start" ]]; then
            echo "[$(date)] ⚠️  $name PID=$pid 已被重用（启动时间变化），清理过期 PID" >&2
            rm -f "$pid_file" "$meta_file"
            return 1
        fi
        local marker="${saved_marker:-$cmd_marker}"
        if [[ -n "$marker" && -n "$actual_cmd" && "$actual_cmd" != *"$marker"* ]]; then
            echo "[$(date)] ⚠️  $name PID=$pid 命令行不匹配（疑为 PID 重用），拒绝接管" >&2
            rm -f "$pid_file" "$meta_file"
            return 1
        fi
    fi
    return 0
}

acquire_service_lock() {
    local name=$1
    local lock_dir="${PID_DIR}/${name}.lock.d"
    if mkdir "$lock_dir" 2>/dev/null; then
        echo $$ > "${lock_dir}/pid"
        return 0
    fi
    local holder
    holder=$(cat "${lock_dir}/pid" 2>/dev/null || true)
    if [[ -n "$holder" ]] && ! kill -0 "$holder" 2>/dev/null; then
        rm -rf "$lock_dir"
        mkdir "$lock_dir" 2>/dev/null && { echo $$ > "${lock_dir}/pid"; return 0; }
    fi
    return 1
}

release_service_lock() {
    rm -rf "${PID_DIR}/${1}.lock.d"
}

graceful_stop_managed_pid() {
    local name=$1 cmd_marker=$2
    local pid_file="${PID_DIR}/${name}.pid"
    if ! is_managed_pid_alive "$name" "$cmd_marker"; then
        rm -f "$pid_file" "${PID_DIR}/${name}.meta"
        return 0
    fi
    local pid
    pid=$(cat "$pid_file" 2>/dev/null || true)
    kill -TERM "$pid" 2>/dev/null || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        if ! kill -0 "$pid" 2>/dev/null; then
            break
        fi
        sleep 1
    done
    if is_managed_pid_alive "$name" "$cmd_marker"; then
        kill -KILL "$pid" 2>/dev/null || true
    fi
    rm -f "$pid_file" "${PID_DIR}/${name}.meta"
}

allow_restart_with_backoff() {
    local name=$1
    local hist_file="${PID_DIR}/${name}.restarts"
    local now cutoff count=0 kept=""
    now=$(date +%s)
    cutoff=$((now - RESTART_WINDOW_SECONDS))
    if [[ -f "$hist_file" ]]; then
        while read -r ts; do
            if [[ -n "$ts" && "$ts" -ge "$cutoff" ]]; then
                kept="${kept}${ts}"$'\n'
                count=$((count + 1))
            fi
        done < "$hist_file"
    fi
    if [[ $count -ge $MAX_RESTARTS_PER_WINDOW ]]; then
        printf "%s" "$kept" > "$hist_file"
        echo "[$(date)] ⛔ $name 在 ${RESTART_WINDOW_SECONDS}s 内已重启 ${count} 次，触发重启风暴保护"
        return 1
    fi
    local backoff=$((BASE_BACKOFF_SECONDS * (1 << count)))
    [[ $backoff -gt $MAX_BACKOFF_SECONDS ]] && backoff=$MAX_BACKOFF_SECONDS
    printf "%s%s\n" "$kept" "$now" > "$hist_file"
    if [[ $count -gt 0 ]]; then
        echo "[$(date)] ⏳ $name 退避 ${backoff}s 后重启..."
        sleep "$backoff"
    fi
    return 0
}

# 启动服务（基于 PID + 启停锁 + 启动时间/命令行校验，严禁按端口号强杀未知进程）
start_service() {
    local name=$1 port=$2 workdir=$3 cmd=$4 health_type=$5 cmd_marker=${6:-}
    local pid_file="${PID_DIR}/${name}.pid"
    local meta_file="${PID_DIR}/${name}.meta"

    if [[ "$name" == "postgres" ]]; then
        if ! $PG_ISREADY -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; then
            echo "[$(date)] PostgreSQL (${PG_HOST}:${PG_PORT}) 未就绪，请检查系统服务"
        fi
        return 0
    fi

    acquire_service_lock "$name" || return 0
    if is_managed_pid_alive "$name" "$cmd_marker"; then
        release_service_lock "$name"
        return 0
    fi
    allow_restart_with_backoff "$name" || { release_service_lock "$name"; return 1; }

    echo "[$(date)] 启动 $name (port $port)..."
    cd "$workdir"
    $cmd >> "$LOG_DIR/${name}.log" 2>&1 &
    local new_pid=$!
    echo "$new_pid" > "$pid_file"
    {
        echo "start_time=$(process_lstart "$new_pid")"
        echo "cmd_marker=$cmd_marker"
    } > "$meta_file"
    date +%s > "$LOG_DIR/${name}_start_time"
    release_service_lock "$name"
}

# 启动frp（带锁防止重复启动）
start_frpc() {
    if pgrep -x frpc >/dev/null 2>&1; then return; fi
    
    # 检查锁文件（防止并发启动）
    local lock_file="$LOG_DIR/frpc.lock"
    if [[ -f "$lock_file" ]]; then
        local lock_pid=$(cat "$lock_file" 2>/dev/null)
        if [[ -n "$lock_pid" ]] && kill -0 "$lock_pid" 2>/dev/null; then
            return  # 有其他进程正在启动frp
        fi
    fi
    
    echo $$ > "$lock_file"
    echo "[$(date)] 启动frp隧道..."
    $FRPC -c "$FRPC_CONF" >> "$LOG_DIR/frpc.log" 2>&1 &
    echo $! > "$LOG_DIR/frpc.pid"
    
    # 等待启动完成
    sleep 2
    
    # 清理锁
    rm -f "$lock_file"
}
# 健康检查（本地服务）- 添加启动宽限期
SERVICE_START_TIME_FILE="$LOG_DIR/service_start_times"

check_health() {
    local name=$1 port=$2 workdir=$3 cmd=$4 health_type=$5 cmd_marker=${6:-}

    # PostgreSQL / Redis 依赖检查：仅记录告警，不因短暂 DB 抖动重启应用进程
    if [[ "$health_type" == "pg" ]]; then
        if ! $PG_ISREADY -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; then
            echo "[$(date)] ⚠️  PostgreSQL (${PG_HOST}:${PG_PORT}) 不可达（仅告警，不重启服务）"
            return 0
        fi
        return 0
    fi

    # Worker 检查（ai-chat-worker / ai-evaluation-worker）：以受管 PID + 命令行归属为准
    if [[ "$health_type" == "worker" ]]; then
        if is_managed_pid_alive "$name" "$cmd_marker"; then
            return 0
        fi
        echo "[$(date)] ⚠️  $name 进程已退出，准备重启..."
        return 1
    fi

    # 启动宽限期：60秒内不检查（防止误判）
    local start_time_file="$LOG_DIR/${name}_start_time"
    if [[ -f "$start_time_file" ]]; then
        local start_time=$(cat "$start_time_file" 2>/dev/null)
        local now=$(date +%s)
        local elapsed=$((now - start_time))
        if [[ $elapsed -lt 60 ]]; then
            return 0
        fi
    fi

    if ! is_managed_pid_alive "$name" "$cmd_marker"; then
        echo "[$(date)] ⚠️  $name 受管进程已退出 (port $port)，准备重启..."
        return 1
    fi

    # Liveness 探针：只探测进程存活，不因数据库短暂异常误杀重启
    local fail_count_file="$LOG_DIR/${name}_fail_count"
    local fail_count=0
    if [[ -f "$fail_count_file" ]]; then
        fail_count=$(cat "$fail_count_file" 2>/dev/null || echo 0)
    fi

    local live_code
    live_code=$(curl -s -o /dev/null -w "%{http_code}" --noproxy "*" --max-time 10 "http://127.0.0.1:$port/health/live" 2>/dev/null || echo "000")
    if [[ "$live_code" != "200" ]]; then
        fail_count=$((fail_count + 1))
        echo $fail_count > "$fail_count_file"

        if [[ $fail_count -ge 3 ]]; then
            echo "[$(date)] ⚠️  $name Liveness HTTP $live_code（连续${fail_count}次失败），优雅重启受管 PID..."
            graceful_stop_managed_pid "$name" "$cmd_marker"
            echo 0 > "$fail_count_file"
            return 1
        else
            echo "[$(date)] ⚠️  $name Liveness HTTP $live_code（第${fail_count}次，等待重试）"
            return 0
        fi
    else
        echo 0 > "$fail_count_file"
    fi
}

# 外部接口检查
check_external() {
    local name=$1 url=$2 auth_header=$3
    
    # 添加重试机制（连续3次失败才算异常）
    local fail_count_file="$LOG_DIR/external_${name}_fail_count"
    local fail_count=0
    if [[ -f "$fail_count_file" ]]; then
        fail_count=$(cat "$fail_count_file" 2>/dev/null || echo 0)
    fi
    
    local code
    if [[ -n "$auth_header" ]]; then
        code=$(curl -s -o /dev/null -w "%{http_code}" --noproxy "*" --max-time 30 -H "$auth_header" "$url" 2>/dev/null || echo "000")
    else
        code=$(curl -s -o /dev/null -w "%{http_code}" --noproxy "*" --max-time 30 "$url" 2>/dev/null || echo "000")
    fi
    
    if [[ "$code" == "200" ]] || [[ "$code" == "201" ]] || [[ "$code" == "401" ]] || [[ "$code" == "403" ]]; then
        echo "[$(date)] ✅ $name 正常 (HTTP $code)" >> "$LOG_DIR/external-api.log"
        echo 0 > "$fail_count_file"
        return 0
    else
        fail_count=$((fail_count + 1))
        echo $fail_count > "$fail_count_file"
        
        # 连续3次失败才报异常
        if [[ $fail_count -ge 3 ]]; then
            echo "[$(date)] ⚠️  $name 异常 (HTTP $code，连续${fail_count}次失败)" >> "$LOG_DIR/external-api.log"
            echo 0 > "$fail_count_file"
            return 1
        else
            echo "[$(date)] ⚠️  $name 超时 (HTTP $code，第${fail_count}次，等待重试)" >> "$LOG_DIR/external-api.log"
            return 0
        fi
    fi
}

# 外部接口监控（每5分钟）
check_external_services() {
    echo "$EXTERNAL_SERVICES" | while IFS='|' read -r name url check_type auth_header; do
        check_external "$name" "$url" "$auth_header"
    done
}

check_frpc() {
    if ! pgrep -x frpc >/dev/null 2>&1; then
        echo "[$(date)] ⚠️  frp隧道挂了，重启中..."
        return 1
    fi
}

show_status() {
    echo "=== 全部服务状态 ==="
    echo ""
    
    # PostgreSQL（从配置读取主机与端口）
    if $PG_ISREADY -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; then
        echo "  PostgreSQL (${PG_HOST}:${PG_PORT}): ✅"
    else
        echo "  PostgreSQL (${PG_HOST}:${PG_PORT}): ❌"
    fi

    # 本地服务（基于受管 PID 与 Liveness/Readiness，不按端口猜进程）
    echo "$SERVICES" | tail -n +2 | while IFS='|' read -r name port workdir cmd health_type cmd_marker; do
        if is_managed_pid_alive "$name" "$cmd_marker"; then
            local pid
            pid=$(cat "${PID_DIR}/${name}.pid")
            if [[ "$health_type" == "http" ]]; then
                local ready_code
                ready_code=$(curl -s -o /dev/null -w "%{http_code}" --noproxy "*" --max-time 3 "http://127.0.0.1:${port}/health/ready" 2>/dev/null || echo "000")
                echo "  $name ($port): ✅ PID=$pid (ready HTTP $ready_code)"
            else
                echo "  $name (worker): ✅ PID=$pid"
            fi
        else
            echo "  $name: ❌"
        fi
    done
    
    # 外部接口
    echo ""
    echo "  --- 外部接口 ---"
    echo "$EXTERNAL_SERVICES" | while IFS='|' read -r name url check_type; do
        local code
        code=$(curl -s -o /dev/null -w "%{http_code}" --noproxy "*" --max-time 5 "$url" 2>/dev/null || echo "000")
        if [[ "$code" == "200" ]] || [[ "$code" == "201" ]] || [[ "$code" == "401" ]] || [[ "$code" == "403" ]]; then
            echo "  $name: ✅ (HTTP $code)"
        else
            echo "  $name: ❌ (HTTP $code)"
        fi
    done
    
    if pgrep -x frpc >/dev/null 2>&1; then
        echo "  frp隧道: ✅"
    else
        echo "  frp隧道: ❌"
    fi
    
    if [[ -f "$LOG_DIR/watchdog.pid" ]] && kill -0 "$(cat "$LOG_DIR/watchdog.pid")" 2>/dev/null; then
        echo "  守护进程: ✅ PID=$(cat "$LOG_DIR/watchdog.pid")"
    else
        echo "  守护进程: ❌"
    fi
}

case "${1:-start}" in
    start)
        echo "[$(date)] 🔍 守护进程启动（PostgreSQL+4个服务+frp+2个外部接口）"
        echo $$ > "$LOG_DIR/watchdog.pid"
        
        # 启动所有本地服务
        echo "$SERVICES" | while IFS='|' read -r name port workdir cmd health_type cmd_marker; do
            start_service "$name" "$port" "$workdir" "$cmd" "$health_type" "$cmd_marker" || true
        done
        start_frpc
        
        # 等待服务启动完成（防止误判）
        echo "[$(date)] ⏳ 等待服务启动..."
        sleep 10
        
        # 初始外部接口检查
        check_external_services
        
        external_counter=0
        
        # 监控循环
        while true; do
            # 本地服务检查（每10秒）
            echo "$SERVICES" | while IFS='|' read -r name port workdir cmd health_type cmd_marker; do
                check_health "$name" "$port" "$workdir" "$cmd" "$health_type" "$cmd_marker" || start_service "$name" "$port" "$workdir" "$cmd" "$health_type" "$cmd_marker" || true
            done
            check_frpc || start_frpc
            
            # 外部接口检查（每5分钟）
            external_counter=$((external_counter + 1))
            if [[ $((external_counter % 30)) -eq 0 ]]; then
                check_external_services
            fi
            
            sleep $CHECK_INTERVAL
        done
        ;;
    stop)
        echo "[$(date)] 停止守护进程..."
        [[ -f "$LOG_DIR/watchdog.pid" ]] && kill "$(cat "$LOG_DIR/watchdog.pid")" 2>/dev/null || true
        ;;
    status)
        show_status
        ;;
    restart)
        $0 stop
        sleep 2
        $0 start
        ;;
    service)
        # 单服务控制：./watchdog.sh service <name> {start|stop|restart|status}
        target_name="${2:-}"
        target_action="${3:-status}"
        if [[ -z "$target_name" ]]; then
            echo "用法: $0 service <name> {start|stop|restart|status}"
            echo "可用服务名: tech-transfer-api ai-agent ai-chat-worker ai-evaluation-worker postgres"
            exit 1
        fi
        found=0
        while IFS='|' read -r name port workdir cmd health_type cmd_marker; do
            if [[ "$name" != "$target_name" ]]; then
                continue
            fi
            found=1
            case "$target_action" in
                start)
                    start_service "$name" "$port" "$workdir" "$cmd" "$health_type" "$cmd_marker"
                    ;;
                stop)
                    echo "[$(date)] 停止 $name..."
                    graceful_stop_managed_pid "$name" "$cmd_marker"
                    ;;
                restart)
                    graceful_stop_managed_pid "$name" "$cmd_marker"
                    sleep 2
                    start_service "$name" "$port" "$workdir" "$cmd" "$health_type" "$cmd_marker"
                    ;;
                status|*)
                    if [[ "$name" == "postgres" ]]; then
                        $PG_ISREADY -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1 \
                            && echo "  postgres: ✅" || echo "  postgres: ❌"
                    else
                        pid_file="${PID_DIR}/${name}.pid"
                        if [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null; then
                            echo "  $name: ✅ PID=$(cat "$pid_file")"
                        else
                            echo "  $name: ❌"
                        fi
                    fi
                    ;;
            esac
        done <<< "$SERVICES"
        if [[ $found -eq 0 ]]; then
            echo "未知服务: $target_name"
            echo "可用服务名: tech-transfer-api ai-agent ai-chat-worker ai-evaluation-worker postgres"
            exit 1
        fi
        ;;
    *)
        echo "用法: $0 {start|stop|status|restart|service <name> <action>}"
        exit 1
        ;;
esac
