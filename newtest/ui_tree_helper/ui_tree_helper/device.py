"""设备封装: 包装 hmdriver2.HdcWrapper, 支持无设备模式(测试用)"""

from __future__ import annotations
import json
import logging
import subprocess
import threading
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)


class DeviceWrapper:
    """设备操作封装

    优先使用 hmdriver2, 如果不可用则降级到 hdc shell 命令。
    支持注入 mock 数据用于测试。

    优化:
    - dump_hierarchy_fast(): 合并dumpLayout+cat为一条shell命令, 跳过file recv
    - get_window_size(): 缓存分辨率(不会变化)
    - current_app(): 可从UI树提取包名, 跳过aa dump
    """

    def __init__(self, serial: str = ""):
        self.serial = serial
        self._hdc = None
        self._hdc_socket = None  # 快速 TCP 连接
        self._mock_hierarchy: Optional[dict] = None
        self._mock_screenshot: Optional[str] = None
        self._mock_window_size: Optional[Tuple[int, int]] = None
        self._mock_current_app: Optional[Tuple[str, str]] = None
        # 缓存: 分辨率不会变化, 只获取一次
        self._cached_window_size: Optional[Tuple[int, int]] = None

        if serial:
            self._init_hdc()
            self._init_hdc_socket()

    def _init_hdc(self):
        """初始化 hmdriver2 连接"""
        try:
            from hmdriver2.hdc import HdcWrapper
            self._hdc = HdcWrapper(self.serial)
            logger.info(f"设备已连接: {self.serial}")
        except Exception as e:
            logger.warning(f"hmdriver2 初始化失败: {e}, 将使用降级模式")
            self._hdc = None

    def _init_hdc_socket(self):
        """初始化快速 TCP 连接 (绕过 hdc CLI 进程启动开销)"""
        try:
            from .hdc_socket import HdcSocket
            if HdcSocket.is_available():
                self._hdc_socket = HdcSocket(self.serial)
                logger.info(f"HdcSocket 已就绪: {self.serial}")
            else:
                logger.info("hdc server 不可用, 将使用 subprocess")
        except Exception as e:
            logger.warning(f"HdcSocket 初始化失败: {e}")

    @property
    def is_connected(self) -> bool:
        return self._hdc is not None or self._mock_hierarchy is not None

    # --- mock 注入 (测试用) ---

    def set_mock_hierarchy(self, data: dict):
        """注入 mock 控件树数据"""
        self._mock_hierarchy = data

    def set_mock_window_size(self, size: Tuple[int, int]):
        self._mock_window_size = size

    def set_mock_current_app(self, pkg: str, page: str):
        self._mock_current_app = (pkg, page)

    # --- 设备操作 ---

    def dump_hierarchy(self) -> dict:
        """获取控件树 JSON

        优先 hmdriver2 (dumpLayout+file recv), 回退到 HdcSocket (dumpLayout+cat)。
        """
        if self._mock_hierarchy is not None:
            return self._mock_hierarchy

        if self._hdc:
            return self._hdc.dump_hierarchy()

        # hmdriver2 不可用时, 回退到 HdcSocket 快速模式
        if self._hdc_socket:
            return self._dump_via_hdc_socket()

        raise RuntimeError("设备未连接且未注入 mock 数据")

    def dump_hierarchy_fast(self) -> dict:
        """快速获取控件树 JSON (合并shell命令, 跳过file recv)

        优先使用 HdcSocket (TCP直连, ~1.3s), 回退到 subprocess (~2.8s)。
        """
        if self._mock_hierarchy is not None:
            return self._mock_hierarchy

        if not self.serial:
            raise RuntimeError("设备未连接且未注入 mock 数据")

        return self._dump_via_hdc_socket() if self._hdc_socket else self._dump_via_subprocess()

    def _dump_via_hdc_socket(self) -> dict:
        """通过 HdcSocket 获取控件树"""
        tmp = f'/data/local/tmp/{self.serial}_fast.json'
        cmd = f"uitest dumpLayout -p {tmp} 2>/dev/null && cat {tmp}"
        try:
            text = self._hdc_socket.shell(cmd, timeout=20)
            if text:
                return self._parse_hierarchy_json(text)
        except Exception as e:
            logger.warning(f"dump_via_hdc_socket 失败: {e}, 降级到 subprocess")

        return self._dump_via_subprocess()

    def _dump_via_subprocess(self) -> dict:
        """通过 subprocess 获取控件树 (最慢的回退)"""
        tmp = f'/data/local/tmp/{self.serial}_fast.json'
        cmd = f"uitest dumpLayout -p {tmp} 2>/dev/null && cat {tmp}"
        try:
            result = subprocess.run(
                f'hdc -t {self.serial} shell "{cmd}"',
                shell=True, capture_output=True, timeout=20
            )
            text = result.stdout.decode('utf-8', errors='replace')
            return self._parse_hierarchy_json(text)
        except subprocess.TimeoutExpired:
            logger.error("dump_via_subprocess: 超时")
            return {}
        except Exception as e:
            logger.error(f"dump_hierarchy_fast: {e}")
            return {}

    def get_window_size(self) -> Tuple[int, int]:
        """获取设备屏幕分辨率(缓存结果)

        优先使用 HdcSocket (~0.12s), 回退到 hmdriver2 (~1.5s)。
        """
        if self._mock_window_size:
            return self._mock_window_size

        # 缓存: 分辨率不会变化, 只获取一次
        if self._cached_window_size is not None:
            return self._cached_window_size

        # 优先使用 HdcSocket
        if self._hdc_socket:
            try:
                output = self._hdc_socket.shell("hidumper -s RenderService -a screen")
                size = self._parse_display_size_from_text(output)
                if size != (0, 0):
                    self._cached_window_size = size
                    return size
            except Exception as e:
                logger.warning(f"get_window_size (socket) 失败: {e}")

        # 回退到 hmdriver2
        if self._hdc:
            size = self._hdc.display_size()
            if size != (0, 0):
                self._cached_window_size = size
                return size
            size = self._parse_display_size()
            if size != (0, 0):
                self._cached_window_size = size
            return size

        return (0, 0)

    @staticmethod
    def _parse_hierarchy_json(text: str) -> dict:
        """从输出文本中提取 JSON 部分"""
        for i, line in enumerate(text.splitlines()):
            stripped = line.strip()
            if stripped.startswith('[') or stripped.startswith('{'):
                try:
                    return json.loads('\n'.join(text.splitlines()[i:]))
                except json.JSONDecodeError:
                    continue
        logger.warning("dump_hierarchy_fast: 无法从输出中解析JSON")
        return {}

    @staticmethod
    def _parse_display_size_from_text(text: str) -> Tuple[int, int]:
        """从 hidumper 输出文本解析分辨率"""
        import re
        m = re.search(r'render\s+resolution\s*=\s*(\d+)x(\d+)', text, re.IGNORECASE)
        if not m:
            m = re.search(r'activeMode:\s*(\d+)x(\d+)', text, re.IGNORECASE)
        if m:
            return (int(m.group(1)), int(m.group(2)))
        return (0, 0)

    def _parse_display_size(self) -> Tuple[int, int]:
        """手动解析 hidumper 输出获取分辨率 (subprocess 降级)"""
        import subprocess
        try:
            result = subprocess.run(
                f'hdc -t {self.serial} shell "hidumper -s RenderService -a screen"',
                shell=True, capture_output=True, text=True, timeout=15
            )
            return self._parse_display_size_from_text(result.stdout)
        except Exception as e:
            logger.warning(f"手动解析分辨率失败: {e}")
        return (0, 0)

    def current_app(self) -> Tuple[str, str]:
        """获取当前前台应用 (package_name, page_name)

        优先使用 HdcSocket (~0.17s), 回退到 hmdriver2 (~1.5s)。
        """
        if self._mock_current_app:
            return self._mock_current_app

        # 优先使用 HdcSocket
        if self._hdc_socket:
            try:
                output = self._hdc_socket.shell("aa dump -l")
                pkg, page = self._parse_current_app(output)
                if pkg:
                    return (pkg, page)
            except Exception as e:
                logger.warning(f"current_app (socket) 失败: {e}")

        # 回退到 hmdriver2
        if self._hdc:
            return self._hdc.current_app()

        return ("", "")

    @staticmethod
    def _parse_current_app(output: str) -> Tuple[str, str]:
        """从 aa dump -l 输出解析当前前台应用

        优先查找 FOREGROUND 状态的 mission，避免误取 BACKGROUND 的桌面 mission。
        aa dump -l 输出格式:
          Mission ID #114  mission name #[#com.jd.hm.mall:entry:EntryAbility] ...
            state #FOREGROUND
        """
        import re
        # 方法1: 找FOREGROUND状态之前的最近mission name
        # 先分割为mission块
        blocks = re.split(r'Mission ID #\d+', output)
        for block in blocks:
            if 'state #FOREGROUND' in block:
                m = re.search(r'mission name\s*#\[#([^\]:]+)', block)
                if m:
                    return (m.group(1), "")
        # 方法2: 回退到第一个mission（兼容旧逻辑）
        m = re.search(r'mission name\s*#\[#([^\]:]+)', output)
        if m:
            return (m.group(1), "")
        return ("", "")

    def tap(self, x: int, y: int):
        """点击屏幕坐标"""
        if self._hdc_socket:
            self._hdc_socket.shell(f"uitest uiInput click {x} {y}")
            return
        if self._hdc:
            self._hdc.tap(x, y)
            return
        self._shell(f"uitest uiInput click {x} {y}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, speed: int = 1000):
        """滑动操作"""
        if self._hdc_socket:
            self._hdc_socket.shell(f"uitest uiInput swipe {x1} {y1} {x2} {y2} {speed}")
            return
        if self._hdc:
            self._hdc.swipe(x1, y1, x2, y2, speed)
            return
        self._shell(f"uitest uiInput swipe {x1} {y1} {x2} {y2} {speed}")

    def send_key(self, key_code: int):
        """发送按键事件"""
        if self._hdc_socket:
            self._hdc_socket.shell(f"uitest uiInput keyEvent {key_code}")
            return
        if self._hdc:
            self._hdc.send_key(key_code)
            return
        self._shell(f"uitest uiInput keyEvent {key_code}")

    def input_text(self, x: int, y: int, text: str):
        """在指定坐标输入文本"""
        if self._hdc_socket:
            self._hdc_socket.shell(f"uitest uiInput inputText {x} {y} {text}")
            return
        if self._hdc:
            self._hdc.input_text(x, y, text)
            return
        self._shell(f"uitest uiInput inputText {x} {y} {text}")

    def screenshot(self, save_path: str) -> str:
        """截屏并保存到本地（传统方式，~4-6s）"""
        if self._hdc:
            return self._hdc.screenshot(save_path)
        raise RuntimeError("设备未连接, 无法截屏")

    def screenshot_fast(self, save_path: str = "") -> str:
        """快速截屏并保存到本地（~0.8-2s）

        优先使用 HdcSocket（~0.8s），回退到单次subprocess（~2s）。
        使用 snapshot_display + cat 合并命令，避免3次subprocess开销。

        Args:
            save_path: 保存路径，为空则自动生成临时文件

        Returns:
            保存的文件路径
        """
        import tempfile, os, time

        if not save_path:
            save_path = os.path.join(tempfile.gettempdir(), f"screenshot_{int(time.time())}.jpg")

        # 优先 HdcSocket（~0.8s: capture 0.5s + cat 0.3s）
        if self._hdc_socket:
            try:
                return self._screenshot_via_socket(save_path)
            except Exception as e:
                logger.warning(f"HdcSocket截屏失败: {e}, 降级到subprocess")

        # 回退: 单次subprocess（~2s）
        return self._screenshot_via_subprocess(save_path)

    def _screenshot_via_socket(self, save_path: str) -> str:
        """通过 HdcSocket 快速截屏（~0.8s）

        步骤:
        1. shell("snapshot_display -f /tmp/_ss.jpeg") → 设备端截屏 (~0.5s)
        2. shell_raw("cat /tmp/_ss.jpeg") → 读取JPEG二进制 (~0.3s)
        3. shell("rm /tmp/_ss.jpeg") → 清理 (~0.01s)

        注意: snapshot_display要求后缀必须为.jpeg，不能用.jpg
        """
        tmp = f"/data/local/tmp/_ss_{self.serial[-4:]}.jpeg"

        # 1. 截屏到设备
        self._hdc_socket.shell(f"snapshot_display -f {tmp}")

        # 2. 读取二进制数据
        data = self._hdc_socket.shell_raw(f"cat {tmp}")

        if not data or len(data) < 100:
            raise RuntimeError(f"截图数据为空或过小: {len(data)} bytes")

        # 3. 清理临时文件
        self._hdc_socket.shell(f"rm -f {tmp}")

        # 4. 写入本地文件
        with open(save_path, "wb") as f:
            f.write(data)

        logger.info(f"截屏完成(HdcSocket): {save_path} ({len(data)} bytes)")
        return save_path

    def _screenshot_via_subprocess(self, save_path: str) -> str:
        """通过单次subprocess截屏（~2s）

        合并 snapshot_display + cat + rm 为一条命令，避免3次subprocess开销。
        注意: snapshot_display要求后缀必须为.jpeg，不能用.jpg
        """
        import subprocess

        tmp = f"/data/local/tmp/_ss_{self.serial[-4:]}.jpeg"
        cmd = f'snapshot_display -f {tmp} && cat {tmp} && rm -f {tmp}'

        try:
            result = subprocess.run(
                f'hdc -t {self.serial} shell "{cmd}"',
                shell=True, capture_output=True, timeout=20
            )
            data = result.stdout
            if not data or len(data) < 100:
                raise RuntimeError(f"截图数据为空或过小: {len(data)} bytes")

            with open(save_path, "wb") as f:
                f.write(data)

            logger.info(f"截屏完成(subprocess): {save_path} ({len(data)} bytes)")
            return save_path
        except subprocess.TimeoutExpired:
            logger.error("截屏超时")
            raise RuntimeError("截屏超时")

    def start_app(self, package: str, ability: str = ""):
        """启动应用"""
        cmd = f"aa start -a {ability} -b {package}" if ability else f"aa start -b {package}"
        if self._hdc_socket:
            self._hdc_socket.shell(cmd)
            return
        if self._hdc:
            self._hdc.start_app(package, ability)
            return
        self._shell(cmd)

    def stop_app(self, package: str):
        """强制停止应用"""
        if self._hdc_socket:
            self._hdc_socket.shell(f"aa force-stop {package}")
            return
        if self._hdc:
            self._hdc.stop_app(package)
            return
        self._shell(f"aa force-stop {package}")

    def _shell(self, cmd: str):
        """通过 hdc shell 执行命令(降级模式)"""
        import subprocess
        full_cmd = f'hdc -t {self.serial} shell "{cmd}"'
        subprocess.run(full_cmd, shell=True, timeout=30)


def list_devices() -> list:
    """列出所有已连接的 HarmonyOS 设备序列号"""
    try:
        from hmdriver2.hdc import list_devices
        return list_devices()
    except ImportError:
        # 降级: 手动解析 hdc list targets
        import subprocess
        result = subprocess.run(
            ["hdc", "list", "targets"], capture_output=True, text=True, timeout=10
        )
        lines = result.stdout.strip().split("\n")
        return [l.strip() for l in lines if l.strip() and l.strip() != "[Empty]"]
