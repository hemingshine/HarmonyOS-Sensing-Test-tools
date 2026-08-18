---
name: Feedback - Work Style
description: User preferences for applying modification documents, verification, and documentation
type: feedback
recallCount: 0
---

Apply all modification documents completely and carefully, then verify according to their requirements. When multiple documents exist, later documents may contain corrections to earlier ones — apply them in dependency order (P0 fixes first).

**Why:** The user provided 4 detailed defect documents where later documents (Doc 4) corrected regressions introduced by earlier documents (Docs 1-3). Applying out-of-order causes crashes.

**How to apply:**
1. Read ALL documents before making changes
2. Apply P0 regression fixes first (documents that correct prior fixes)
3. Then apply structural/contract fixes
4. Run comprehensive import + logic verification after all changes
5. Fix any syntax errors introduced during editing (e.g., `from __future__` must be first, string escaping in generated code)
6. After all docs applied, re-verify that `__all__` exports match actual imports — adding imports without updating `__all__` silently breaks the public API
7. After real-device testing, write a comprehensive fix log (the user explicitly asked for "足够详细" detailed documentation)

**Key pitfalls found during editing:**
- codegen.py f-strings with nested braces (`{{self.d.sn}}`) and line continuations are extremely error-prone — prefer simpler string construction
- When inserting new methods into classes, check that the old code after a `return` statement is fully removed — dead code remnants cause SyntaxErrors or duplicate method definitions
- `pip install -e .` must be re-run after modifying `__init__.py` exports, or Python's namespace package detection will serve stale `__path__` entries
- When testing `normalize_action`, pass `ActionDefinition(target={...})` not `WidgetInfo` — `target` is `Dict[str, Any]`, not a dataclass
- `AppProfile` package names are specific: `com.jd.hm.mall` (not `com.jingdong.app.mall`), `com.xunmeng.pinduoduo.hos` (not `com.xunmeng.pinduoduo`)
- When HdcSocket fails in real-device context but works in isolation, check that the caller is using the correct socket reference (not a stale local variable from before reconnect)

**User explicitly asked for real-device testing after all docs are applied** — don't consider the work "done" until on-device verification is attempted.
**User wants detailed fix logs** — when completing a batch of fixes, produce a comprehensive markdown document with per-item details.

**Prefer minimal-input workflows** — user expects to only provide the project path and have everything else auto-detected (device SN, config, flows). Don't ask for information that can be programmatically discovered.
**Why:** User explicitly stated "理论上我只需要告诉你current_test,剩下的都由你来检测和完成" — they want to give one piece of info and have the agent handle the rest autonomously.
**How to apply:** Auto-detect device SN, host_config, flow JSONs, etc. Only ask the user for info that truly cannot be programmatically discovered (e.g., which device if multiple connected).

**Review code BEFORE running tests** — don't rush to execute; first audit the codebase for inconsistencies, conflicts, and correctness.
**Why:** User repeatedly caught me running tests with incorrect entry points (using catch_debug.py instead of catch_app_mem_info_debug.py) and with inconsistent code. User said "先别急着跑，先检查当前的代码" and "你的记忆去哪里了，代码写的有问题吧".
**How to apply:** Before any test run, verify: (1) correct entry point script, (2) all paths and imports consistent, (3) no hardcoded values that break on different machines, (4) docs match code.

**Project knowledge must live in project docs, not just agent memory.**
**Why:** User said "这些记忆要存在debugtool里面 不要只记在agent里面哦" — agent memory is invisible to humans; docs/debug_knowledge.md is the source of truth.
**How to apply:** Every workflow rule, path, and configuration must be written into `docs/debug_knowledge.md` or other project files. Agent memory supplements but does not replace project documentation. After updating agent memory, also update the corresponding project doc.

**Full audit for new-computer portability.**
**Why:** User said "全部都再检视一遍，确保不会有冲突和bug，迁移到新的电脑就可以直接使用" — the project must be clone-and-run.
**How to apply:** When completing a batch of changes, do a full consistency sweep: compile all files, check imports, verify no hardcoded paths/SNs, confirm .gitignore covers runtime artifacts, ensure docs match code, verify install.bat works.
