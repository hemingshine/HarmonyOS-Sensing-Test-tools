"""统一动作执行器：ActionDefinition → 设备操作（坐标优先，XComponent 友好）。"""
import time
import logging

logger = logging.getLogger(__name__)

class ActionExecutor:
    """把 ActionDefinition 映射到设备操作（坐标优先，XComponent 友好）。"""

    def __init__(self, dw):
        self.dw = dw  # DeviceWrapper

    def execute(self, action, step=None) -> bool:
        atype = action.action_type
        target = action.target
        params = action.normalized_params or action.params
        try:
            if atype == 'launch_app':
                pkg = params.get('package_name', params.get('package', ''))
                ability = params.get('ability', 'EntryAbility')
                self.dw.start_app(pkg, ability)
                time.sleep(4)
            elif atype == 'tap':
                x, y = target.get('x', 0), target.get('y', 0)
                if x and y:
                    self.dw.tap(x, y)
                time.sleep(2)
            elif atype in ('swipe', 'fling'):
                x1, y1 = target.get('x', 630), target.get('y', 1360)
                direction = params.get('direction', 'UP').upper()
                vel = params.get('velocity_px_s') or max(int(params.get('speed', 0)*1000), 2000)
                if atype == 'fling' and vel < 4000:
                    vel = 4000
                elif atype == 'swipe' and vel < 2000:
                    vel = 2000
                dist = params.get('distance_px', 1200)
                if dist < 1200:
                    dist = 1200
                dx, dy = {'UP': (0, -1), 'DOWN': (0, 1),
                          'LEFT': (-1, 0), 'RIGHT': (1, 0)}[direction]
                self.dw.swipe(x1, y1, x1 + dx*dist, y1 + dy*dist, vel)
                time.sleep(2)
            elif atype == 'back':
                self.dw.send_key(2)
                time.sleep(2)
            elif atype == 'home':
                self.dw.send_key(3)
                time.sleep(2)
            elif atype == 'input_text':
                text = params.get('text', '')
                x, y = target.get('x', 0), target.get('y', 0)
                if x and y:
                    self.dw.tap(x, y)
                    time.sleep(1)
                if text:
                    self.dw.input_text(x, y, text)
                time.sleep(2)
            else:
                return False
            return True
        except Exception as e:
            logger.debug(f"ActionExecutor 执行失败: {e}")
            return False
