#!/system/bin/sh
# ============================================================
# 端侧UI树录制脚本 v1.0
#
# 在HarmonyOS设备上循环采集uitest dumpLayout，自动去重，
# 录制完成后由PC端发送STOP信号停止，再拉取数据解析。
#
# 用法: sh /data/local/tmp/urec/recorder.sh [poll_interval_ms]
# 停止: 在PC端执行 hdc -t <sn> shell "touch /data/local/tmp/urec/STOP"
#
# 输出:
#   /data/local/tmp/urec/meta.log    - 元数据(序号|时间戳|文件大小|包名)
#   /data/local/tmp/urec/snapshots/  - 快照JSON文件(snapshot_0001.json ...)
# ============================================================

OUTDIR=/data/local/tmp/urec/snapshots
STOPFILE=/data/local/tmp/urec/STOP
META=/data/local/tmp/urec/meta.log

# 默认800ms间隔（uitest dumpLayout本身约1.15s，总周期约2s）
INTERVAL_MS=${1:-800}

# 初始化
mkdir -p "$OUTDIR"
rm -f "$STOPFILE"
echo "# urec_meta_start|$(date +%s%N)" > "$META"

IDX=0
LAST_SIZE=""
LAST_CONTENT_HASH=""

# 主循环
while [ ! -f "$STOPFILE" ]; do
    # 清理旧dump文件
    rm -f /data/local/tmp/layout_*.json

    # 执行dump
    uitest dumpLayout >/dev/null 2>&1

    # 找到dump输出文件（文件名是动态hash，需要glob查找）
    DUMP=""
    for f in /data/local/tmp/layout_*.json; do
        if [ -f "$f" ]; then
            DUMP="$f"
            break
        fi
    done

    if [ -n "$DUMP" ]; then
        # 获取文件大小用于去重
        SIZE=$(wc -c < "$DUMP" 2>/dev/null)

        # 去重策略：文件大小相同则跳过（大部分UI不变时跳过重复帧）
        if [ "$SIZE" = "$LAST_SIZE" ]; then
            rm -f "$DUMP"
        else
            IDX=$((IDX + 1))
            SEQ=$(printf "%04d" $IDX)
            mv "$DUMP" "$OUTDIR/snapshot_${SEQ}.json"

            # 获取前台应用包名
            PKG=""
            SBPID=$(pidof com.ohos.sceneboard 2>/dev/null)
            if [ -n "$SBPID" ]; then
                # 从/proc/pid/cmdline提取包名（用\0分隔，取第一个com.开头的）
                RAW=$(cat /proc/$SBPID/cmdline 2>/dev/null)
                # 提取com.开头的部分
                for word in $RAW; do
                    case "$word" in
                        com.*)
                            PKG="$word"
                            break
                            ;;
                    esac
                done
            fi

            # 获取屏幕尺寸（从dump文件中提取bounds的右下角）
            DISPLAY_SIZE=""
            # 用head取前几行找bounds（避免cat整个大文件）
            BOUNDS_LINE=$(grep -o '\[[0-9]*,[0-9]*\]\[[0-9]*,[0-9]*\]' "$OUTDIR/snapshot_${SEQ}.json" 2>/dev/null | tail -1)
            if [ -n "$BOUNDS_LINE" ]; then
                DISPLAY_SIZE="$BOUNDS_LINE"
            fi

            # 写入元数据: 序号|纳秒时间戳|文件大小|包名|屏幕尺寸
            echo "${SEQ}|$(date +%s%N)|${SIZE}|${PKG}|${DISPLAY_SIZE}" >> "$META"

            LAST_SIZE="$SIZE"
        fi
    fi

    # 等待间隔
    # 优先用usleep（微秒），否则用sleep 1
    if command -v usleep >/dev/null 2>&1; then
        usleep "${INTERVAL_MS}000" 2>/dev/null
    else
        # 没有usleep时，用shell循环做短等待（粗略）
        SLEEP_SEC=1
        if [ "$INTERVAL_MS" -ge 1000 ]; then
            SLEEP_SEC=$((INTERVAL_MS / 1000))
        else
            SLEEP_SEC=1
        fi
        sleep "$SLEEP_SEC" 2>/dev/null
    fi
done

# 退出时记录
echo "# urec_meta_stop|$(date +%s%N)" >> "$META"

# 清理STOP文件（让PC端知道脚本已退出）
rm -f "$STOPFILE"

# 输出统计
echo "urec done: $IDX snapshots captured"
