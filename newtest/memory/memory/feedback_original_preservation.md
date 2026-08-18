---
name: Original test case preservation
description: Original test cases backed up to ui-test-generate/archive/original/, modifications applied directly in current_test
type: feedback
recallCount: 0
---

原始用例备份到 ui-test-generate/archive/original/，测试工程(current_test)中直接修改（修改后就是最终可用版本）。
**Why:** 用户明确：调试的目的就是修复测试工程中的用例，修完就要能用。原始用例需要保留是为了对比意图，不是在工作副本上改。
**How to apply:**
1. 开始debug前，将 current_test 中的原始用例复制到 `ui-test-generate/archive/original/<app_name>/`
2. 原始用例位置: `current_test/perfModel/ResourceUsageCase/offload/changjing/base/` — 不是 offload/single/ 或 debug_scripts/
3. 在 current_test 原位置直接修改用例
4. debug完成后，将修改后的文件与 archive/original/ 中的原始对比，确认意图未偏移
5. 告知用户修改了哪些文件及与原始的差异

**重要：archive/ 目录仅用于原始用例备份。运行时截图/快照使用 debu/snapshots/，debug_perceive截图使用 debug_screens/。**
