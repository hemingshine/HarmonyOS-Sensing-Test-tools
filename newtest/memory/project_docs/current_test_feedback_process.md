---
name: Feedback - Debug Process
description: Must follow step-by-step debug workflow; only test failing cases; use debug_perceive for screenshots
type: feedback
recallCount: 0
---

**Rule:** 只测试失败的用例，不要跑全量；必须用debug_perceive一步一步截图感知后再修复，不要凭猜测改代码。

**Why:** 用户反复强调：1) 修复阶段只跑失败的用例，不要每次都跑全量（浪费时间）；2) 必须一步一步截图观察实际界面，根据截图判断问题，而不是看错误消息就直接猜测修改。

**How to apply:**
- 设置testCaseList_base.xlsx只把失败的用例设RUN=Y，其他设RUN=N
- 使用debug_perceive逐步骤执行，每步截图观察实际界面
- 根据截图判断问题根因，再修改代码
- 修复后只跑该用例验证，确认通过后再处理下一个
