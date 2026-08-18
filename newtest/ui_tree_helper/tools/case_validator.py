# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
测试用例交互式调试工具 (REPL模式)

保持UiDriver会话，支持快速交互式验证。
驱动只初始化一次，后续命令即时响应。

用法：
    python tools/case_validator.py
    python tools/case_validator.py --sn FMR0223926019319

交互命令：
    基础操作：
      dump / d             导出当前屏幕UI树摘要
      search <text>        在UI树中搜索文本
      find <selector>      验证BY选择器 (如 find BY.text("购物车"))
      tap <text>           点击文本控件
      tap <x> <y>          点击坐标
      swipe up/down/left/right [num]  滑动
      back                 返回
      home                 回到桌面
      input <text>         在当前焦点输入框输入文本
      longpress <text>     长按控件
      screenshot           截图保存

    应用操作：
      launch <app_name>    启动应用(按名称)
      launch-pkg <pkg>     启动应用(按包名)
      stop <pkg>           停止应用

    用例验证：
      case <filepath>      提取并验证用例中所有选择器
      case-steps <filepath> 逐步骤显示用例(每步暂停等待回车)

    工具：
      tree [path]          保存完整UI树JSON到文件(默认%TEMP%/uitree_full.json)
      help                 显示帮助
      quit / q             退出
"""

import cmd
import json
import os
import re
import subprocess
import sys
import tempfile
import time


def get_device_sn():
    """自动获取连接的设备序列号"""
    try:
        result = subprocess.check_output("hdc list targets", shell=True, text=True, timeout=10)
        lines = result.strip().split('\n')
        return lines[0].strip() if lines else None
    except Exception:
        return None


def dump_ui_tree_via_hdc(sn):
    """通过hdc shell获取UI树(不依赖Hypium)"""
    try:
        result = subprocess.check_output(
            f'hdc -t {sn} shell uitest dumpLayout', shell=True, text=True, timeout=20
        )
        remote_path = result[result.find("/"):].strip().split('\n')[0].strip()
        if not remote_path:
            return None
        local_path = os.path.join(tempfile.gettempdir(), "_uitree_dump.json")
        subprocess.run(f'hdc -t {sn} file recv {remote_path} {local_path}',
                       shell=True, timeout=10, capture_output=True)
        subprocess.run(f'hdc -t {sn} shell rm {remote_path}',
                       shell=True, timeout=10, capture_output=True)
        with open(local_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"dump失败: {e}")
        return None


def parse_nodes(tree, depth=0):
    """递归解析UI树 — 委托给 record.snapshot.traverse_dump_layout"""
    from ui_tree_helper.record.snapshot import traverse_dump_layout
    nodes, _ = traverse_dump_layout(tree)
    return nodes


def safe_print(text):
    """安全打印，处理Windows GBK编码"""
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode('gbk', errors='replace').decode('gbk'))


class DeviceSession:
    """保持UiDriver会话的设备交互器"""

    def __init__(self, sn=None):
        self.sn = sn or get_device_sn()
        if not self.sn:
            raise RuntimeError("未找到连接的设备")
        self._d = None
        self._cached_tree = None
        self._cached_time = 0

    @property
    def d(self):
        """延迟初始化UiDriver"""
        if self._d is None:
            from hypium import UiDriver
            safe_print(f"正在连接设备 {self.sn}...")
            self._d = UiDriver.connect(device_sn=self.sn, connector='hdc')
            safe_print(f"设备连接成功，屏幕: {self._d.get_display_size()}")
        return self._d

    def refresh_tree(self):
        """刷新UI树缓存"""
        self._cached_tree = dump_ui_tree_via_hdc(self.sn)
        self._cached_time = time.time()
        return self._cached_tree

    def get_tree(self):
        """获取缓存的UI树(超过3秒自动刷新)"""
        if self._cached_tree is None or (time.time() - self._cached_time) > 3:
            self.refresh_tree()
        return self._cached_tree

    # ---- 打印UI树 ----
    def print_ui(self):
        tree = self.get_tree()
        if not tree:
            safe_print("无法获取UI树")
            return
        nodes = parse_nodes(tree)
        safe_print(f"\nUI节点: {len(nodes)} 个 | 有文本/可点击的节点：")
        safe_print(f"{'深度':>4} | {'类型':<22} | {'文本':<35} | {'ID':<18} | {'位置':<25} | 点击")
        safe_print(f"{'-'*4}-+-{'-'*22}-+-{'-'*35}-+-{'-'*18}-+-{'-'*25}-+-{'-'*4}")
        for n in nodes:
            if n["text"] or n["clickable"] == "true":
                t = n["text"][:35] if n["text"] else ""
                tp = n["type"][:22] if n["type"] else ""
                id_ = n["id"][:18] if n["id"] else ""
                b = n["bounds"][:25] if n["bounds"] else ""
                safe_print(f"{n['depth']:>4} | {tp:<22} | {t:<35} | {id_:<18} | {b:<25} | {n['clickable']}")

    # ---- 搜索 ----
    def search(self, text):
        tree = self.get_tree()
        if not tree:
            safe_print("无法获取UI树")
            return
        nodes = parse_nodes(tree)
        matches = [n for n in nodes if text in n["text"] or text in n["id"] or text in n["type"]]
        if matches:
            safe_print(f"找到 {len(matches)} 个匹配：")
            for m in matches:
                safe_print(f"  [{m['type']}] text='{m['text']}' id='{m['id']}' bounds={m['bounds']}")
        else:
            safe_print(f"未找到 '{text}'，当前屏幕文本节点：")
            for n in nodes:
                if n["text"]:
                    safe_print(f"  [{n['type']}] '{n['text']}'")

    # ---- 验证选择器 ----
    def find_selector(self, selector_str):
        """验证BY选择器"""
        from hypium import BY
        try:
            if "BY.text(" in selector_str:
                text = re.search(r'BY\.text\(["\'](.+?)["\']\)', selector_str).group(1)
                elem = self.d.find_component(BY.text(text))
            elif "BY.type(" in selector_str:
                type_ = re.search(r'BY\.type\(["\'](.+?)["\']\)', selector_str).group(1)
                elem = self.d.find_component(BY.type(type_))
            elif "BY.key(" in selector_str:
                key = re.search(r'BY\.key\(["\'](.+?)["\']\)', selector_str).group(1)
                elem = self.d.find_component(BY.key(key))
            else:
                safe_print(f"不支持格式: {selector_str}")
                safe_print("支持: BY.text('xxx'), BY.type('xxx'), BY.key('xxx')")
                return

            if elem:
                safe_print(f"[OK] {selector_str}")
            else:
                safe_print(f"[FAIL] {selector_str}")
                self.search(selector_str.split('"')[1] if '"' in selector_str else selector_str)
        except Exception as e:
            safe_print(f"[ERROR] {e}")

    # ---- 交互操作 ----
    def tap(self, arg1, arg2=None):
        """点击控件或坐标"""
        from hypium import BY
        try:
            if arg2 is not None:
                x, y = float(arg1), float(arg2)
                self.d.touch((x, y), wait_time=0.5)
                safe_print(f"已点击 ({x}, {y})")
            else:
                self.d.touch(BY.text(arg1), wait_time=1)
                safe_print(f"已点击 '{arg1}'")
            self._cached_tree = None
        except Exception as e:
            safe_print(f"点击失败: {e}")
            self.search(arg1 if arg2 is None else "")

    def swipe_dir(self, direction, num=1):
        """滑动"""
        from ui_tree_helper.actions import swipe
        from hypium.model import UiParam
        dir_map = {"up": UiParam.UP, "down": UiParam.DOWN,
                   "left": UiParam.LEFT, "right": UiParam.RIGHT}
        d = dir_map.get(direction.lower())
        if not d:
            safe_print(f"方向无效: {direction}，支持: up/down/left/right")
            return
        swipe(self.d, d, num=num, sleep=1)
        safe_print(f"已{direction}滑动 {num} 次")
        self._cached_tree = None

    def back(self):
        self.d.swipe_to_back()
        self.d.wait(1)
        safe_print("已返回")
        self._cached_tree = None

    def home(self):
        self.d.press_home()
        self.d.wait(1)
        safe_print("已回桌面")
        self._cached_tree = None

    def input_text(self, text):
        """在焦点输入框输入文本"""
        from hypium import BY
        try:
            self.d.input_text(BY.focused(), text)
            self.d.wait(1)
            safe_print(f"已输入: {text}")
        except Exception:
            try:
                self.d.input_text(BY.type("TextInput"), text)
                self.d.wait(1)
                safe_print(f"已输入(TextInput): {text}")
            except Exception as e:
                safe_print(f"输入失败: {e}")
                self.search("TextInput")
        self._cached_tree = None

    def long_press(self, text):
        from hypium import BY
        try:
            self.d.touch(BY.text(text), mode="long", wait_time=1)
            safe_print(f"已长按 '{text}'")
            self._cached_tree = None
        except Exception as e:
            safe_print(f"长按失败: {e}")
            self.search(text)

    def screenshot(self):
        path = os.path.join(tempfile.gettempdir(), "screenshot.png")
        self.d.capture_screen(path, in_pc=True)
        safe_print(f"截图已保存: {path}")

    def launch_app(self, app_name):
        from hypium import Launcher
        Launcher.go_home(self.d)
        self.d.wait(1)
        Launcher.start_app(self.d, app_name=app_name)
        self.d.wait(3)
        safe_print(f"已启动: {app_name}")
        self._cached_tree = None

    def launch_pkg(self, pkg):
        self.d.start_app(package_name=pkg)
        self.d.wait(3)
        safe_print(f"已启动: {pkg}")
        self._cached_tree = None

    def stop_app(self, pkg):
        self.d.stop_app(package_name=pkg)
        self.d.wait(1)
        safe_print(f"已停止: {pkg}")
        self._cached_tree = None

    def save_tree(self, path=None):
        path = path or os.path.join(tempfile.gettempdir(), "uitree_full.json")
        tree = self.get_tree()
        if tree:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(tree, f, indent=2, ensure_ascii=False)
            safe_print(f"UI树已保存: {path}")
        else:
            safe_print("无法获取UI树")

    def validate_case(self, filepath):
        """验证用例中所有BY选择器"""
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        pattern = r'BY\.(text|type|key)\(["\']([^"\']*)["\']\)'
        matches = re.findall(pattern, content)
        if not matches:
            safe_print("未找到BY选择器")
            return

        safe_print(f"\n从 {os.path.basename(filepath)} 提取到 {len(matches)} 个选择器：")
        ok, fail = 0, 0
        for m_type, m_val in matches:
            sel = f'BY.{m_type}("{m_val}")'
            tree = self.get_tree()
            if tree:
                nodes = parse_nodes(tree)
                found = any(m_val in n["text"] or m_val in n["id"] or m_val in n["type"] for n in nodes)
                if found:
                    safe_print(f"  [OK] {sel}")
                    ok += 1
                else:
                    safe_print(f"  [FAIL] {sel}")
                    close = [n for n in nodes if n["text"] and any(c in n["text"] for c in m_val[:2])]
                    if close:
                        safe_print(f"        相似节点: {[(n['type'], n['text'][:30]) for n in close[:3]]}")
                    fail += 1
            else:
                safe_print(f"  [ERROR] {sel} - 无法获取UI树")
            self._cached_tree = None

        safe_print(f"\n结果: {ok} 通过, {fail} 未找到")

    def step_through_case(self, filepath):
        """逐步骤展示用例，每步暂停等待回车"""
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()

        pattern = r'@[\w.]*step_method\s*\n\s*def (case_step_\d+)\(self\):\s*\n\s*"""(.+?)"""'
        steps = re.findall(pattern, content, re.DOTALL)

        if not steps:
            safe_print("未找到case_step_N方法")
            return

        safe_print(f"\n{'='*60}")
        safe_print(f"用例: {os.path.basename(filepath)}")
        safe_print(f"共 {len(steps)} 个步骤")
        safe_print(f"{'='*60}")

        for i, (method_name, doc) in enumerate(steps):
            safe_print(f"\n--- 步骤 {i+1}/{len(steps)}: {doc.strip()} ---")
            safe_print("按回车继续，输入q退出...")
            user_input = input().strip().lower()
            if user_input == 'q':
                break


class CaseValidatorCLI(cmd.Cmd):
    """交互式命令行"""

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.prompt = f"[{session.sn}]> "

    def do_dump(self, arg):
        """dump / d — 导出当前屏幕UI树"""
        self.session.print_ui()

    def do_d(self, arg):
        """别名: dump"""
        self.do_dump(arg)

    def do_search(self, arg):
        """search <text> — 在UI树中搜索文本"""
        if not arg:
            safe_print("用法: search <text>")
            return
        self.session.search(arg)

    def do_find(self, arg):
        """find <selector> — 验证BY选择器 (如 find BY.text("购物车"))"""
        if not arg:
            safe_print('用法: find BY.text("购物车") 或 find BY.type("Button")')
            return
        self.session.find_selector(arg)

    def do_tap(self, arg):
        """tap <text> 或 tap <x> <y> — 点击控件或坐标"""
        parts = arg.strip().split()
        if len(parts) == 2:
            try:
                self.session.tap(parts[0], parts[1])
            except ValueError:
                self.session.tap(arg)
        elif len(parts) == 1 and parts[0]:
            self.session.tap(parts[0])
        else:
            safe_print("用法: tap <text> 或 tap <x> <y>")

    def do_swipe(self, arg):
        """swipe up/down/left/right [num] — 滑动"""
        parts = arg.strip().split()
        if not parts:
            safe_print("用法: swipe up/down/left/right [num]")
            return
        direction = parts[0]
        num = int(parts[1]) if len(parts) > 1 else 1
        self.session.swipe_dir(direction, num)

    def do_back(self, arg):
        """back — 返回"""
        self.session.back()

    def do_home(self, arg):
        """home — 回到桌面"""
        self.session.home()

    def do_input(self, arg):
        """input <text> — 在焦点输入框输入文本"""
        if not arg:
            safe_print("用法: input <text>")
            return
        self.session.input_text(arg)

    def do_longpress(self, arg):
        """longpress <text> — 长按控件"""
        if not arg:
            safe_print("用法: longpress <text>")
            return
        self.session.long_press(arg)

    def do_screenshot(self, arg):
        """screenshot — 截图"""
        self.session.screenshot()

    def do_launch(self, arg):
        """launch <app_name> — 启动应用(名称)"""
        if not arg:
            safe_print("用法: launch 京东")
            return
        self.session.launch_app(arg)

    def do_launch_pkg(self, arg):
        """launch-pkg <pkg> — 启动应用(包名)"""
        if not arg:
            safe_print("用法: launch-pkg com.jd.hm.mall")
            return
        self.session.launch_pkg(arg)

    def do_stop(self, arg):
        """stop <pkg> — 停止应用"""
        if not arg:
            safe_print("用法: stop com.jd.hm.mall")
            return
        self.session.stop_app(arg)

    def do_tree(self, arg):
        """tree [path] — 保存完整UI树JSON"""
        self.session.save_tree(arg if arg else None)

    def do_case(self, arg):
        """case <filepath> — 验证用例所有选择器"""
        if not arg:
            safe_print("用法: case <filepath>")
            return
        self.session.validate_case(arg)

    def do_case_steps(self, arg):
        """case-steps <filepath> — 逐步骤展示用例"""
        if not arg:
            safe_print("用法: case-steps <filepath>")
            return
        self.session.step_through_case(arg)

    def do_quit(self, arg):
        """quit / q — 退出"""
        safe_print("退出")
        return True

    def do_q(self, arg):
        """别名: quit"""
        return self.do_quit(arg)

    def do_help(self, arg):
        """help — 显示帮助"""
        safe_print("\n命令列表：")
        safe_print("  dump / d              导出当前屏幕UI树")
        safe_print("  search <text>         搜索UI树中的文本")
        safe_print("  find <selector>       验证BY选择器 (如 find BY.text('购物车'))")
        safe_print("  tap <text/x y>        点击控件或坐标")
        safe_print("  swipe <dir> [num]     滑动 (up/down/left/right)")
        safe_print("  back                  返回")
        safe_print("  home                  回桌面")
        safe_print("  input <text>          输入文本")
        safe_print("  longpress <text>      长按控件")
        safe_print("  screenshot            截图")
        safe_print("  launch <name>         启动应用(名称)")
        safe_print("  launch-pkg <pkg>      启动应用(包名)")
        safe_print("  stop <pkg>            停止应用")
        safe_print("  tree [path]           保存完整UI树JSON")
        safe_print("  case <file>           验证用例选择器")
        safe_print("  case-steps <file>     逐步骤展示用例")
        safe_print("  quit / q              退出")
        safe_print()

    def default(self, line):
        safe_print(f"未知命令: {line}，输入 help 查看帮助")


def main():
    import argparse
    parser = argparse.ArgumentParser(description='测试用例交互式调试工具')
    parser.add_argument('--sn', default=None, help='设备序列号')
    args = parser.parse_args()

    try:
        session = DeviceSession(args.sn)
    except RuntimeError as e:
        print(f"错误: {e}")
        sys.exit(1)

    cli = CaseValidatorCLI(session)
    safe_print(f"\n交互式调试工具已就绪 (设备: {session.sn})")
    safe_print("输入 help 查看命令，quit 退出\n")
    cli.cmdloop()


if __name__ == '__main__':
    main()
