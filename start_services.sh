#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
# 南山科转通 — 服务启动脚本（M6: 进程守护 + L4: worker 守护）
#
# 功能：
#   1. 启动 tech-transfer-api（FastAPI 主服务）
#   2. 启动 ai-agent（AI Agent 服务）
#   3. 启动 ai-chat-worker（AI 对话异步任务，run_ai_chat_worker.py）
#   4. 启动 ai-evaluation-worker（成果评估异步任务，run_ai_worker.py）
#   5. 健康检查 + 自动重启（简易 supervisor）
#   6. 日志落盘 + 轮转
#
# 用法：
#   ./start_services.sh start     # 启动所有服务（后台守护）
#   ./start_services.sh stop      # 停止所有服务
#   ./start_services.sh restart   # 重启所有服务
#   ./start_services.sh status    # 查看服务状态
#   ./start_services.sh logs      # 查看日志（tail -f）
#   ./start_services.sh health    # 健康检查
#
# 环境变量：
#   APP_ENV=production  LOG_DIR=/var/log/nanshan  可通过 .env 或环境变量覆盖
# ─────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_DIR="${SCRIPT_DIR}/tech-transfer-service"
AI_AGENT_DIR="${SCRIPT_DIR}/nanshan-ai-agent"
LOG_DIR="${LOG_DIR:-${SCRIPT_DIR}/logs}"
PID_DIR="${SCRIPT_DIR}/.pids"

# 服务配置
MAIN_PORT="${PORT:-8787}"
AI_AGENT_PORT="${AI_AGENT_PORT:-8001}"
PG_HOST="${DB_HOST:-127.0.0.1}"
PG_PORT="${DB_PORT:-5432}"
REDIS_URL="${REDIS_URL:-redis://127.0.0.1:6379/0}"
HEALTH_URL="http://127.0.0.1:${MAIN_PORT}/health/live"
READY_URL="http://127.0.0.1:${MAIN_PORT}/health/ready"
AI_HEALTH_URL="http://127.0.0.1:${AI_AGENT_PORT}/health/live"
AI_READY_URL="http://127.0.0.1:${AI_AGENT_PORT}/health/ready"

# 守护配置
MAX_RESTART_ATTEMPTS=5
RESTART_DELAY=3
HEALTH_CHECK_INTERVAL=30

# 颜色
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# ── 工具函数 ──────────────────────────────────────────────
log_info()  { echo -e "${GREEN}[INFO]${NC}  $(date '+%Y-%m-%d %H:%M:%S') $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $(date '+%Y-%m-%d %H:%M:%S') $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $(date '+%Y-%m-%d %H:%M:%S') $*"; }

ensure_dirs() {
    mkdir -p "${LOG_DIR}" "${PID_DIR}"
}

# ── 进程管理 ──────────────────────────────────────────────
is_owned_pid() {
    local name="$1" pidfile="${PID_DIR}/${1}.pid" metafile="${PID_DIR}/${1}.meta"
    [[ -f "${pidfile}" ]] || return 1
    local pid
    pid=$(cat "${pidfile}" 2>/dev/null || true)
    [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null || return 1
    if [[ -f "${metafile}" ]]; then
        local saved_start actual_start
        saved_start=$(grep '^start_time=' "${metafile}" 2>/dev/null | head -n 1 | cut -d= -f2- || true)
        actual_start=$(ps -p "${pid}" -o lstart= 2>/dev/null | xargs || true)
        if [[ -n "${saved_start}" && -n "${actual_start}" && "${saved_start}" != "${actual_start}" ]]; then
            rm -f "${pidfile}" "${metafile}"
            return 1
        fi
    fi
    return 0
}

start_process() {
    local name="$1" workdir="$2" cmd="$3" logfile="$4" pidfile="${PID_DIR}/${1}.pid" metafile="${PID_DIR}/${1}.meta"
    local lockdir="${PID_DIR}/${1}.lock.d"
    if ! mkdir "${lockdir}" 2>/dev/null; then
        log_warn "${name} 启停锁被占用，跳过重复启动"
        return 0
    fi
    trap 'rm -rf "'"${lockdir}"'"' RETURN

    if is_owned_pid "${name}"; then
        log_warn "${name} 已在运行 (PID=$(cat "${pidfile}"))"
        return 0
    fi

    log_info "启动 ${name}..."
    cd "${workdir}"
    nohup ${cmd} >> "${logfile}" 2>&1 &
    local pid=$!
    echo "${pid}" > "${pidfile}"
    {
        echo "start_time=$(ps -p "${pid}" -o lstart= 2>/dev/null | xargs || true)"
        echo "service=${name}"
    } > "${metafile}"
    log_info "${name} 已启动 (PID=${pid}, 日志: ${logfile})"
}

stop_process() {
    local name="$1" pidfile="${PID_DIR}/${1}.pid" metafile="${PID_DIR}/${1}.meta"

    if ! is_owned_pid "${name}"; then
        rm -f "${pidfile}" "${metafile}"
        log_warn "${name} 未在运行"
        return 0
    fi

    local pid
    pid=$(cat "${pidfile}")
    log_info "停止 ${name} (PID=${pid})..."
    kill "${pid}" 2>/dev/null || true
    for i in {1..10}; do
        if ! kill -0 "${pid}" 2>/dev/null; then
            break
        fi
        sleep 1
    done
    if is_owned_pid "${name}"; then
        log_warn "${name} 未响应 SIGTERM，发送 SIGKILL"
        kill -9 "${pid}" 2>/dev/null || true
    fi
    rm -f "${pidfile}" "${metafile}"
    log_info "${name} 已停止"
}

status_process() {
    local name="$1" pidfile="${PID_DIR}/${1}.pid"

    if [[ -f "${pidfile}" ]] && kill -0 "$(cat "${pidfile}")" 2>/dev/null; then
        echo -e "  ${GREEN}●${NC} ${name} (PID=$(cat "${pidfile}"))"
    else
        echo -e "  ${RED}○${NC} ${name} (未运行)"
    fi
}

# ── 健康检查 ──────────────────────────────────────────────
check_health() {
    local url="$1" name="$2"
    if curl -sf --max-time 5 "${url}" > /dev/null 2>&1; then
        echo -e "  ${GREEN}✓${NC} ${name} 健康"
        return 0
    else
        echo -e "  ${RED}✗${NC} ${name} 不可达"
        return 1
    fi
}

# ── 启动命令 ──────────────────────────────────────────────
get_main_cmd() {
    local venv_activate="${SERVICE_DIR}/.venv/bin/activate"
    if [[ -f "${venv_activate}" ]]; then
        # D13: source是shell builtin，nohup无法执行；改用bash -c
        echo "bash -c 'source ${venv_activate} && exec python app.py'"
    else
        echo "python3 app.py"
    fi
}

get_ai_agent_cmd() {
    local venv_activate="${AI_AGENT_DIR}/.venv/bin/activate"
    if [[ -f "${venv_activate}" ]]; then
        echo "bash -c 'source ${venv_activate} && exec uvicorn app.main:app --host 127.0.0.1 --port ${AI_AGENT_PORT}'"
    else
        echo "python3 -m uvicorn app.main:app --host 127.0.0.1 --port ${AI_AGENT_PORT}"
    fi
}

get_chat_worker_cmd() {
    # AI Chat Worker（run_ai_chat_worker.py）：AI 对话异步任务执行链
    local venv_activate="${SERVICE_DIR}/.venv/bin/activate"
    if [[ -f "${venv_activate}" ]]; then
        echo "bash -c 'source ${venv_activate} && exec python tools/run_ai_chat_worker.py'"
    else
        echo "python3 tools/run_ai_chat_worker.py"
    fi
}

get_worker_cmd() {
    # AI Evaluation Worker（run_ai_worker.py）：成果评估异步任务，与 Chat Worker 严格分离
    local venv_activate="${SERVICE_DIR}/.venv/bin/activate"
    if [[ -f "${venv_activate}" ]]; then
        echo "bash -c 'source ${venv_activate} && exec python tools/run_ai_worker.py'"
    else
        echo "python3 tools/run_ai_worker.py"
    fi
}

# 统一服务清单（与 watchdog.sh 一致）
ALL_SERVICES="tech-transfer-api ai-agent ai-chat-worker ai-evaluation-worker"

# ── 主逻辑 ────────────────────────────────────────────────
start_all_services() {
    # 统一启动 4 个服务（tech-transfer-api / ai-agent / ai-chat-worker / ai-evaluation-worker）
    start_process "tech-transfer-api" "${SERVICE_DIR}" "$(get_main_cmd)" \
        "${LOG_DIR}/tech-transfer-api.log"
    sleep 2

    start_process "ai-agent" "${AI_AGENT_DIR}" "$(get_ai_agent_cmd)" \
        "${LOG_DIR}/ai-agent.log"
    sleep 2

    start_process "ai-chat-worker" "${SERVICE_DIR}" "$(get_chat_worker_cmd)" \
        "${LOG_DIR}/ai-chat-worker.log"
    sleep 1

    start_process "ai-evaluation-worker" "${SERVICE_DIR}" "$(get_worker_cmd)" \
        "${LOG_DIR}/ai-evaluation-worker.log"
}

cmd_start() {
    ensure_dirs
    log_info "=== 启动南山科转通服务 ==="

    start_all_services

    echo ""
    log_info "=== 服务状态 ==="
    cmd_status
    echo ""
    log_info "=== 健康检查 ==="
    cmd_health

    echo ""
    log_info "日志目录: ${LOG_DIR}"
    log_info "PID 目录: ${PID_DIR}"
    log_info "停止服务: $0 stop"

    # M6: watchdog 守护循环 — 每 HEALTH_CHECK_INTERVAL 秒检查一次健康
    # 进程崩溃时自动重启（最多 MAX_RESTART_ATTEMPTS 次连续失败）
    log_info "=== 启动 watchdog 守护循环（间隔 ${HEALTH_CHECK_INTERVAL}s）==="
    local restart_count=0
    while true; do
        sleep "${HEALTH_CHECK_INTERVAL}"
        local unhealthy=0
        # 检查每个进程是否还活着（统一服务清单）
        for svc_name in ${ALL_SERVICES}; do
            local pidfile="${PID_DIR}/${svc_name}.pid"
            if [[ -f "${pidfile}" ]] && kill -0 "$(cat "${pidfile}")" 2>/dev/null; then
                :  # 进程活着
            else
                log_warn "${svc_name} 进程已退出"
                unhealthy=1
            fi
        done
        # 健康检查（HTTP 端点）
        if ! check_health "${HEALTH_URL}" "tech-transfer-api" > /dev/null 2>&1; then
            unhealthy=1
        fi
        if [[ ${unhealthy} -eq 1 ]]; then
            restart_count=$((restart_count + 1))
            if [[ ${restart_count} -gt ${MAX_RESTART_ATTEMPTS} ]]; then
                log_error "连续 ${MAX_RESTART_ATTEMPTS} 次重启失败，watchdog 退出"
                exit 1
            fi
            log_warn "检测到异常，第 ${restart_count}/${MAX_RESTART_ATTEMPTS} 次重启..."
            cmd_stop
            sleep "${RESTART_DELAY}"
            # 重新启动（不进入新的 watchdog）
            ensure_dirs
            start_all_services
            sleep 2
            log_info "重启完成，继续监控..."
        else
            restart_count=0  # 健康则重置连续失败计数
        fi
    done
}

cmd_stop() {
    log_info "=== 停止南山科转通服务 ==="
    stop_process "ai-evaluation-worker"
    stop_process "ai-chat-worker"
    stop_process "ai-agent"
    stop_process "tech-transfer-api"
    log_info "=== 所有服务已停止 ==="
}

cmd_restart() {
    cmd_stop
    sleep 2
    cmd_start
}

cmd_status() {
    echo "服务状态:"
    status_process "tech-transfer-api"
    status_process "ai-agent"
    status_process "ai-chat-worker"
    status_process "ai-evaluation-worker"
}

cmd_health() {
    local healthy=0
    check_health "${HEALTH_URL}" "tech-transfer-api (liveness)" || healthy=1
    check_health "${READY_URL}" "tech-transfer-api (readiness)" || true
    check_health "${AI_HEALTH_URL}" "ai-agent (liveness)" || healthy=1
    check_health "${AI_READY_URL}" "ai-agent (readiness)" || true
    return ${healthy}
}

cmd_logs() {
    tail -f "${LOG_DIR}"/*.log
}

# ── 入口 ──────────────────────────────────────────────────
case "${1:-start}" in
    start)   cmd_start ;;
    stop)    cmd_stop ;;
    restart) cmd_restart ;;
    status)  cmd_status ;;
    health)  cmd_health ;;
    logs)    cmd_logs ;;
    *)
        echo "用法: $0 {start|stop|restart|status|health|logs}"
        exit 1
        ;;
esac
