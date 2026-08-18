"""录制器共享基类：统一截图、UI树感知、进程清理。"""
import os
import time
import logging
from ..device import DeviceWrapper
from ..utils import safe_print
from .process import ProcessManager

logger = logging.getLogger(__name__)

class BaseRecorder:
    """所有 recorder 的基类，提供复用能力。"""

    def __init__(self, sn: str, work_dir: str = "."):
        self.sn = sn
        self.work_dir = os.path.abspath(work_dir)
        self.pm = ProcessManager(sn)
        self._dw = DeviceWrapper(sn)  # 共享 socket 设备封装

    def screenshot(self, name: str, out_dir: str = "screenshots") -> str:
        """截图（socket 版 ~0.8s），统一 .jpeg 后缀。"""
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, f"{name}.jpeg")
        return self._dw.screenshot_fast(path)

    def capture_tree(self) -> dict:
        """UI树快照（socket 版 ~1.3s）。"""
        from .snapshot import capture_ui_tree_via_hdc
        return capture_ui_tree_via_hdc(self.sn)

    def cleanup(self):
        """清理残留进程+CSV。"""
        self.pm.cleanup_all()

    def stop_app(self, package: str):
        self._dw.stop_app(package)
