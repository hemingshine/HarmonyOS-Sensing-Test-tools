# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
进程管理器 - 管理 uitest uiRecord 及相关进程的生命周期

解决的问题:
1. 残留 uitest / cat /dev/input 进程阻塞 AAMS 连接
2. uiRecord 与 dumpLayout 互斥，需确保只有一个 uitest 进程
3. Windows/设备端进程清理差异
4. 优雅停止 uiRecord（确保 CSV flush）
"""

import subprocess
import time
import sys
import os
import signal
import logging

logger = logging.getLogger(__name__)


class ProcessManager:
    """管理设备端 uitest 进程和 PC 端相关进程"""

    def __init__(self, sn: str):
        self.sn = sn
        self._proc = None  # 当前 uiRecord subprocess

    # ---- 清理 ----

    def kill_device_uittest(self) -> int:
        """杀掉设备端 uitest uiRecord 和 cat /dev/input 进程，保留 daemon

        注意：uitest start-daemon 进程不杀，因为SocketRecorder/FlowPlayer依赖它。
        只杀 uiRecord 和 cat /dev/input 进程。
        """
        killed = 0
        try:
            # 获取所有 uitest 和 cat /dev/input 进程
            out = subprocess.run(
                f'hdc -t {self.sn} shell "ps -ef"',
                shell=True, capture_output=True, text=True, timeout=10
            )
            pids_to_kill = []
            for line in out.stdout.splitlines():
                # 只杀uiRecord和cat /dev/input，不杀start-daemon
                if ('uiRecord' in line or 'cat /dev/input' in line) and 'grep' not in line:
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            pids_to_kill.append(int(parts[1]))
                        except ValueError:
                            pass

            for pid in pids_to_kill:
                try:
                    subprocess.run(
                        f'hdc -t {self.sn} shell "kill -9 {pid}"',
                        shell=True, capture_output=True, timeout=5
                    )
                    killed += 1
                except Exception:
                    pass

            if pids_to_kill:
                time.sleep(2)  # 等待进程真正退出

        except Exception as e:
            logger.warning(f"kill_device_uittest error: {e}")

        if killed:
            logger.info(f"Killed {killed} device process(es)")
        return killed

    def kill_pc_python(self) -> int:
        """杀掉 PC 端残留的 python 进程（排除当前进程）"""
        import os as _os
        my_pid = _os.getpid()
        killed = 0
        try:
            out = subprocess.run(
                'tasklist /FI "IMAGENAME eq python.exe" /FO CSV /NH',
                shell=True, capture_output=True, text=True, timeout=10
            )
            for line in out.stdout.splitlines():
                # CSV format: "python.exe","12345","Console","1","19,564 K"
                parts = line.replace('"', '').split(',')
                if len(parts) >= 2:
                    try:
                        pid = int(parts[1])
                        if pid == my_pid:
                            continue  # 不杀自己
                        subprocess.run(f'taskkill /F /PID {pid}', shell=True, capture_output=True, timeout=5)
                        killed += 1
                    except (ValueError, Exception):
                        pass
        except Exception as e:
            logger.warning(f"kill_pc_python error: {e}")

        if killed:
            logger.info(f"Killed {killed} PC python process(es)")
        return killed

    def cleanup_all(self):
        """清理所有残留进程和设备端录制文件"""
        logger.info("Cleaning up all residual processes...")
        # 先杀设备端（不影响PC端）
        self.kill_device_uittest()
        self._remove_device_csv()
        # 不杀PC端python（会杀掉当前进程）
        logger.info("Cleanup complete")

    def _remove_device_csv(self):
        """删除设备端录制文件"""
        try:
            subprocess.run(
                f'hdc -t {self.sn} shell "rm -f /data/local/tmp/record.csv"',
                shell=True, capture_output=True, timeout=5
            )
        except Exception:
            pass

    # ---- 启动 ----

    def start_uirecord(self, console_output: bool = True, widget_info: bool = True,
                       layout_snapshot: bool = False) -> subprocess.Popen:
        """
        启动 uitest uiRecord

        Args:
            console_output: -c true，实时输出到控制台（推荐开启，控件信息在控制台输出）
            widget_info: -W true，保存控件信息
            layout_snapshot: -l，每次操作后保存布局快照

        Returns:
            subprocess.Popen 进程对象
        """
        # 先清理残留
        self.kill_device_uittest()

        cmd_parts = [f'hdc -t {self.sn} shell "uitest uiRecord record']
        if console_output:
            cmd_parts.append('-c true')
        if widget_info:
            cmd_parts.append('-W true')
        if layout_snapshot:
            cmd_parts.append('-l')
        cmd_parts.append('"')

        cmd = ' '.join(cmd_parts)
        logger.info(f"Starting: {cmd}")

        self._proc = subprocess.Popen(
            cmd, shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0  # 无缓冲，实时输出
        )
        return self._proc

    # ---- 停止 ----

    def stop_uirecord(self, timeout: float = 5.0) -> bool:
        """
        优雅停止 uiRecord 进程

        先尝试 SIGTERM（Windows下是TerminateProcess），然后等待退出。
        如果超时则强制 kill。

        Returns:
            是否成功停止
        """
        if self._proc is None:
            return True

        try:
            # 发送终止信号
            self._proc.terminate()
            try:
                self._proc.wait(timeout=timeout)
                logger.info("uiRecord stopped gracefully")
                return True
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=3)
                logger.warning("uiRecord force killed after timeout")
                return True
        except Exception as e:
            logger.error(f"Error stopping uiRecord: {e}")
            return False
        finally:
            self._proc = None
            # 确保设备端也清理干净
            self.kill_device_uittest()

    # ---- 状态检查 ----

    def is_uirecord_running_on_device(self) -> bool:
        """检查设备端是否有 uitest uiRecord 进程在运行（排除daemon）"""
        try:
            out = subprocess.run(
                f'hdc -t {self.sn} shell "ps -ef | grep uitest | grep -v grep | grep -v start-daemon"',
                shell=True, capture_output=True, text=True, timeout=5
            )
            return 'uiRecord' in out.stdout
        except Exception:
            return False

    def wait_for_uirecord_ready(self, proc: subprocess.Popen, timeout: float = 20.0) -> bool:
        """
        等待 uiRecord 启动就绪

        检测 "Started Recording" 消息或第一条事件输出

        Returns:
            是否成功就绪
        """
        start = time.time()
        while time.time() - start < timeout:
            # 非阻塞检查是否有输出
            line = self._readline_nonblock(proc)
            if line is not None:
                text = line.decode('utf-8', errors='replace').strip()
                if 'Started Recording' in text:
                    logger.info("uiRecord ready")
                    return True
                if 'Error' in text or 'FAIL' in text.upper():
                    logger.error(f"uiRecord start failed: {text}")
                    return False
            else:
                time.sleep(0.1)

        logger.warning("uiRecord ready timeout (no startup message, but may still work)")
        return True  # 可能没捕获到启动消息，但进程可能在运行

    @staticmethod
    def _readline_nonblock(proc: subprocess.Popen) -> bytes | None:
        """非阻塞读取一行（线程队列实现，Windows 管道兼容）。

        首次调用启动后台读线程，后续从队列取。
        """
        if not hasattr(proc, '_read_queue'):
            import queue, threading
            proc._read_queue = queue.Queue()
            def _reader():
                while True:
                    try:
                        line = proc.stdout.readline()
                    except Exception:
                        break
                    if not line:
                        break
                    proc._read_queue.put(line)
            t = threading.Thread(target=_reader, daemon=True)
            t.start()
        try:
            return proc._read_queue.get_nowait()
        except Exception:
            return None


# 便捷函数
def ensure_clean_state(sn: str) -> bool:
    """确保设备处于干净状态，可以启动 uiRecord"""
    pm = ProcessManager(sn)
    pm.cleanup_all()
    # 验证
    if pm.is_uirecord_running_on_device():
        logger.error("uitest still running after cleanup!")
        return False
    return True


def is_uirecord_running(sn: str) -> bool:
    """检查设备端是否有 uitest uiRecord 进程在运行（排除daemon）"""
    try:
        out = subprocess.run(
            f'hdc -t {sn} shell "ps -ef | grep uitest | grep -v grep | grep -v start-daemon"',
            shell=True, capture_output=True, text=True, timeout=5
        )
        return 'uiRecord' in out.stdout
    except Exception:
        return False


def is_uitest_daemon_running(sn: str) -> bool:
    """检查设备端是否有 uitest daemon 进程在运行（含 singleness）"""
    try:
        out = subprocess.run(
            f'hdc -t {sn} shell "ps -ef | grep uitest | grep -v grep"',
            shell=True, capture_output=True, text=True, timeout=5
        )
        # daemon进程的特征：uitest start-daemon
        return 'uitest' in out.stdout
    except Exception:
        return False
