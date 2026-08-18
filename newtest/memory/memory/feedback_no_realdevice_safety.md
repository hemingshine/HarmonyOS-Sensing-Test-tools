---
name: Feedback - No Real-Device Window Safety
description: When real-device verification is unavailable, only touch docs/paths/annotations; defer code-logic changes that need runtime validation
type: feedback
recallCount: 0
---

无实机验证窗口时，修复严格分层：只动文档/路径/注释/标注，代码逻辑改动一律暂缓并记录根因与安全修法，留实机窗口。

**Why:** 用户 2026-08-18 明确"暂时无法实机验证，修改时多看调试日志防止致命错误"。调试日志记录过多个无实机验证贸然改动导致的崩溃（codegen f-string SyntaxError、__init__ 导出不同步、HdcSocket socket 引用过时等）。

**How to apply:**
- **可安全改（纯文档/不碰运行时）**：md/skill 文档路径相对化、记忆去重、docstring 对齐实际行为、注释表述、补索引/标注待修。这类改动不影响代码执行，无实机也能验证（grep/读代码确认）。
- **必须暂缓（碰代码逻辑/导入链）**：
  1. `__init__.py` 导出改动（红线5：需 pip install -e 重装，破坏 __all__ 静态性）
  2. codegen 生成逻辑（红线3：f-string 嵌套大括号陷阱）
  3. 模块顶层 import 调整（如 D1 hypium 延迟导入——actions.py 模块级常量依赖 UiParam，不能简单懒导入，需 PEP562 __getattr__）
  4. 打包结构改动（加 __init__.py 改变导入行为）
- **暂缓项必须记录**：根因定位、安全修法、阻塞原因（为何无实机不能做），写进 DEFECTS_AND_FIXES_5_DEPLOY.md 进度表，避免下次重复排查。
- **改文档前先读代码实证**：如 D18 标注 debu/ 的 2720 是硬编码——读代码发现实为注释参考值，逻辑用 `h*0.955` 比例，非缺陷；又如 D1 以为 __init__ 顶层 import hypium——读代码发现根因在子模块。不读代码凭文档描述改 = 踩坑。
- 关联 [[feedback_work_style]] 的"Review code BEFORE running"、[[feedback_hdc_socket]] 的"实证定位根因"。
