"""共享工具函数: 方向坐标转换, 轮询等待, 前台包名检测, 停止信号, hdc命令, 应用名转换, 安全打印"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import logging
from typing import Callable, Optional, TypeVar

from .constants import DIRECTION_OFFSETS, APP_CN_TO_EN

logger = logging.getLogger(__name__)

T = TypeVar('T')


def safe_print(msg: str):
    """安全打印，处理Windows GBK编码问题

    Windows控制台默认GBK编码，widget text可能包含私有区域Unicode字符（如U+F000+），
    导致UnicodeEncodeError。此函数捕获异常并用GBK replace策略降级输出。
    """
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode('gbk', errors='replace').decode('gbk'))


def sanitize_text(text: str, max_len: int = 20) -> str:
    """清理文本中的私有区域Unicode字符，防止GBK编码错误

    过滤 ord(c) >= 0xF000 的字符替换为 '?'，截断到max_len
    """
    if not text:
        return ""
    return ''.join(c if ord(c) < 0xF000 else '?' for c in text[:max_len])


def direction_to_coords(cx: int, cy: int, direction: str,
                        distance: int = 300) -> tuple[int, int, int, int]:
    """根据中心点和方向计算滑动坐标

    Args:
        cx, cy: 中心点坐标
        direction: "up" / "down" / "left" / "right"
        distance: 滑动像素距离

    Returns:
        (x1, y1, x2, y2) 滑动起止坐标
    """
    if direction not in DIRECTION_OFFSETS:
        raise ValueError(f"无效方向: {direction}, 可选: up/down/left/right")
    dx, dy = DIRECTION_OFFSETS[direction]
    return (cx, cy, cx + dx * distance, cy + dy * distance)


def poll_until(predicate: Callable[[], Optional[T]],
               timeout: float = 10.0,
               interval: float = 1.0) -> Optional[T]:
    """轮询等待直到谓词返回非None值

    Args:
        predicate: 返回目标值(找到)或None(未找到)的函数
        timeout: 总等待时间(秒)
        interval: 轮询间隔(秒)

    Returns:
        predicate返回的目标值, 或None(超时)
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            result = predicate()
            if result is not None:
                return result
        except Exception:
            pass
        time.sleep(interval)
    return None


def get_foreground_package(sn: str) -> str:
    """获取当前前台应用包名

    优先从 aa dump -l 获取前台App包名（state #FOREGROUND），
    降级到 pidof com.ohos.sceneboard + /proc/pid/cmdline

    注意: 单纯用pidof只会返回com.ohos.sceneboard（桌面框架），
    需要aa dump -l才能获取真正的前台App
    """
    try:
        r = subprocess.run(
            f'hdc -t {sn} shell "aa dump -l"',
            shell=True, capture_output=True, text=True, timeout=5000
        )
        # 从aa dump输出中找state #FOREGROUND对应的包名
        current_section_pkg = ''
        for line in r.stdout.split('\n'):
            line = line.strip()
            # 匹配 mission name 中的包名
            m = re.search(r'mission name.*?#(com\.\w+)', line)
            if m:
                current_section_pkg = m.group(1)
            # 匹配 app name
            m2 = re.search(r'app name \[(com\.\w+)\]', line)
            if m2:
                current_section_pkg = m2.group(1)
            # 如果当前section是FOREGROUND，返回
            if 'state #FOREGROUND' in line and current_section_pkg:
                return current_section_pkg
    except Exception:
        pass

    # 降级: pidof方式（可能只返回com.ohos.sceneboard）
    try:
        r = subprocess.run(
            f'hdc -t {sn} shell "pidof com.ohos.sceneboard"',
            shell=True, capture_output=True, text=True, timeout=5000
        )
        pid = r.stdout.strip().split('\n')[0].strip()
        if pid:
            r2 = subprocess.run(
                f'hdc -t {sn} shell "cat /proc/{pid}/cmdline"',
                shell=True, capture_output=True, text=True, timeout=5000
            )
            for p in r2.stdout.split('\x00'):
                p = p.strip()
                if p.startswith('com.'):
                    return p
    except Exception:
        pass
    return ""


def wait_for_stop_signal(stop_file: str, poll_interval: float = 1.0) -> None:
    """等待停止信号文件出现

    阻塞直到指定文件被创建(外部进程创建此文件作为停止信号)
    """
    while not os.path.exists(stop_file):
        time.sleep(poll_interval)


def hdc_shell(sn: str, cmd: str, timeout: int = 15000) -> str:
    """执行 hdc shell 命令并返回输出"""
    try:
        result = subprocess.run(
            f'hdc -t {sn} shell "{cmd}"',
            shell=True, capture_output=True, text=True, timeout=timeout
        )
        return result.stdout
    except subprocess.TimeoutExpired:
        logger.warning(f"hdc shell超时: {cmd}")
        return ""
    except Exception as e:
        logger.error(f"hdc shell异常: {e}")
        return ""


def app_name_to_class_name(app_name: str) -> str:
    """将中文应用名转换为英文类名

    优先使用 APP_CN_TO_EN 映射, 否则移除非ASCII字符
    """
    if app_name.isascii():
        return re.sub(r'[^a-zA-Z0-9]', '', app_name)
    en = APP_CN_TO_EN.get(app_name)
    if en:
        return en
    # 移除非字母数字字符作为降级
    return re.sub(r'[^a-zA-Z0-9]', '', app_name) or "App"
