---
name: harmonyos-debug
description: HarmonyOS UI自动化测试调试规则。通用调试方法论：感知→操作→验证闭环，弹窗处理，checkbox/按钮操作策略，删除验证，设备状态管理。
---

# HarmonyOS UI自动化测试调试规则

**触发条件**：调试京东/电商App测试用例、编写debu目录下的执行脚本、分析测试失败原因时，本技能的规则必须严格执行。

---

## 一、万无一失操作方法论（核心中的核心）

### 1. 截图先行，先看再动
- **任何操作前必须截图确认当前状态**
- 不截图就猜坐标→点错位置不知道→浪费大量时间反复试错
- 每次操作前用perceive()或dump()截图+UI树，看清楚页面状态、按钮位置、checkbox状态
- 不要凭记忆或之前的数据假设当前布局
- **操作后也要截图验证效果**——没看到变化=操作没生效

### 2. Checkbox操作策略（最易出错的交互元素）
- **Checkbox是toggle操作**，点一次翻转状态——已选中再点反而取消
- **判断选中状态的方法**：
  - text含"已选中"=已勾选
  - "未选中"/"勾选"/"未勾选"=未勾选（不同App同一商品可能显示不同文本）
  - text为空（全选checkbox）→通过上下文推断（统计商品checkbox选中数）
- **状态已符合预期→不点；状态不符→点击→截图验证**
- **全选checkbox比逐个勾选风险更高**——部分选中时点全选反而全部取消
- **正确做法**：先点全选checkbox取消所有选中→再只选目标商品
- **不能逐个取消商品checkbox**：点击后UI树重渲染，checkbox位置变化，之前的取消可能没生效

### 3. 按钮定位策略
- **UI树无文本时不能假设含义**——必须截图确认
- 定位优先级：文本精确匹配→文本包含→Button类型+位置→截图辅助→比例坐标降级
- **截图确认Button的实际功能**，不要凭位置猜测（如底部3个无文字Button可能是"快速清理/移入收藏/删除"）
- 确认弹窗通常用`__Common__`类型而非Button，且无文本——按类型+位置定位

### 4. 删除操作必须验证badge/状态变化
- 删除前记录状态（badge数量），删除+确认后再次感知
- badge减少=生效；不变=失败（二次验证后仍不变则返回False）
- badge为空时也需要处理（某些页面不显示badge，需回首页验证）

### 5. 弹窗处理策略
- **弹窗可能在任何操作后出现**——权限弹窗、确认弹窗、广告弹窗
- 每次操作后必须检查是否有弹窗出现
- 弹窗识别方法：
  - UI树中查找`__Common__`类型+可点击+屏幕中央区域
  - 文本搜索"确认"/"取消"/"允许"/"始终允许"
- 处理流程：检测到弹窗→截图确认类型→按需点击确认/取消→验证弹窗消失
- **确认弹窗的"确认"按钮通常在右侧，"取消"在左侧**

### 6. 操作后状态感知与回退
- 每次点击后如果结果异常，立即dump()确认当前状态
- 用Back回到上一步，重新尝试
- **不要在错误状态上继续操作**——会导致连锁错误
- 操作后页面没变化=操作失败，必须感知到变化才算成功

### 7. UI树刷新后位置会变化
- 点击checkbox后，UI树会重新渲染，节点坐标可能改变（页面滚动或重排）
- **每次点击后必须重新refresh UI树再读取节点位置**，不能用旧的坐标做后续操作
- UI树checked属性可能不更新（始终False），但操作实际生效——需通过后续效果验证

---

## 二、调试方法论

### 1. 隔离问题步骤
- 只调试失败的那一步，不跑全流程
- 成功步骤不需要反复验证——浪费时间
- 隔离方法：直接从失败步骤的初始状态开始测试

### 2. 先在设备上测试确认操作有效，再改代码
- 凭想象改代码然后跑全流程=浪费时间
- 隔离问题步骤→在设备上用短脚本测试→截图确认每步→确认可行→再写进代码

### 3. 发现必须记录到记忆
- 同样的错反复犯——每次发现新的坐标、布局、坑点，立即写入记忆文件
- 开始探索前先读记忆

### 4. 感知到错误必须阻止传播
- action函数必须返回bool：True=成功，False=失败
- FlowExecutor根据返回值决定继续或recovery，不能只打WARNING
- **感知≠判断≠行动**——有数据但不用它来阻断错误流，等于没有验证

### 5. 感知不只是读状态，还要判断"怎么到这里的"
- recovery导致页面意外跳转=流程上下文断裂
- 前序步骤失败时，后续步骤的前提条件不成立，不能继续按原计划
- cart_badge等状态量的来源必须可追溯

---

## 三、设备状态管理

### 1. 每次重跑前必须初始化设备到干净状态
- force-stop目标App + clear_recent=True + 回桌面
- 不要假设App会自动回到首页——必须验证

### 2. 用例开头杀所有应用，结尾退回桌面+等待5s+杀进程
- 用例开头：`aa force-stop`目标App + clear_recent=True
- 用例结尾：`ops.go_home()` + `time.sleep(5)` + `aa force-stop`目标App

### 3. 特殊页面Back键行为
- 京东结算页Back键无效——必须force-stop后重新启动
- 其他App也可能有类似情况，遇到Back无效时尝试force-stop

---

## 四、工具链约束

- **hdc CLI**每次subprocess调用~1.4s，用HdcSocket直连(8710)绕过
- adb虽快98x但HarmonyOS不可用
- **hmdriver2 bug**：display_size()返回(0,0)，current_app()返回(None,None)
- **uitest dumpLayout**不带-p时stdout只输出路径非JSON，需-p+cat
- -a参数(字体属性)慢4倍别用
- **Windows上hdc命令不用text=True；print()需flush=True；Unicode字符需encode('gbk','replace')**
- 坐标点击 > node ID点击（uitest uiInput click x y更可靠）
- Back键 > 左边缘滑动手势
- 桌面图标clickable=False，用aa start -a EntryAbility
- **截图感知(avg 0.46s)比UI树感知(avg 1.84s)快4倍——截图做主感知，UI树做操作辅助**
- **uitest uiInput inputText语法**：`inputText <x> <y> <text>`（需坐标），`text <text>`（在已聚焦位置输入）。不是`inputText "text"`
- **Web视图中的搜索框**：searchBox/metaballNode类型，非TextInput——PDD首页=metaballNode，搜索页=searchBox

---

## 五、交互元素定位策略

### 定位优先级（通用）
1. **文本精确匹配**（最快最可靠）
2. **文本包含匹配**（处理文本前缀/后缀）
3. **UI树类型+位置**（Button/Checkbox/__Common__类型+区域限制）
4. **截图辅助定位**（LLM看截图确认位置）
5. **比例坐标降级**（最后手段）

### 合理性检查
- 730×730的clickable节点是容器不是按钮
- "去结算"按钮典型尺寸200×60，搜索时限制宽100-500、高30-120
- 商品checkbox尺寸20-80px，在左侧(x<w*0.15)
- 底部操作栏区域：y: 0.85h-0.91h，TabBar在y>0.91h

### find_button策略
1. 文本搜索（精确/包含）
2. UI树Button类型+区域
3. 截图定位
4. 比例坐标中心点

### find_checkbox策略
1. Checkbox类型+区域（优先全选checkbox）
2. 商品行小checkbox（左侧小尺寸）
3. 截图定位
4. 比例坐标

---

## 六、图片感知回退策略

- 优先用UI树定位操作目标（快速~1.7s，结构化信息）
- UI树无法一步解决问题时→等待截图感知结果再决策
- 截图感知~0.5s，信息全但推理需LLM介入
- perceive_with_fallback：UI树查找→等待重试→返回None时调用方查看截图
- find_image_btn中价格与加号的水平距离在双列布局下可达485-600px，dx阈值必须≥600

---

## 七、检查清单（每次写debu脚本时逐条核对）

- [ ] action函数返回bool？
- [ ] 前序步骤失败时后续步骤depends_on跳过？
- [ ] 每次操作后感知验证？感知到错误是否返回False？
- [ ] clickable节点做了合理性检查（尺寸范围）？
- [ ] 重跑前clear_recent=True？
- [ ] 截图确认每步操作前后的页面状态？
- [ ] checkbox点击后重新refresh UI树再读位置？
- [ ] 编辑模式下先取消全选再选目标商品？
- [ ] 删除后验证badge变化？
- [ ] 弹窗检测+处理？
- [ ] 文本描述走不通时，是否回头看了原始用例未注释代码的意图？
- [ ] action返回False后recovery成功，是否能标记为RECOVERED（而非永远FAIL）？

---

## 八、debu工程模块说明

```
<工程根>/debu/
├── device_ops.py        — 设备操作封装（hdc shell, 截图, UI树, 通用操作）
├── perceive_tool.py     — 页面感知工具（detect_page_type, perceive, find_text_coord）
├── ui_interact.py       — 通用UI交互验证（InteractiveSession: 感知→定位→操作→验证）
├── cart_ops.py          — 购物车操作（enter_cart, deselect_all_via_selectall, select_cart_item, enter_edit_mode, delete_selected, delete_cart_item, checkout）
├── app_ops_jd.py        — 京东App专属操作（搜索, 加购, 金刚区导航）
├── flow_executor.py     — 流程执行器（步骤定义+依赖+recovery+重试）
├── debug_cart.py         — 泛化调试工具（dump/checkout/delete/interactive模式）
├── run_jingdong_0040.py  — 0040测试用例（商品浏览+加购）
├── run_jingdong_0050.py  — 0050测试用例（购物车结算+删除）
├── run_jingdong_0070.py  — 0070测试用例（以图搜物）
└── run_pinduoduo_0010.py  — 拼多多0010测试用例（商品搜索浏览）
```

### 核心模块API速查

**InteractiveSession** (`ui_interact.py`):
- `from_ops_pt(ops, pt)` — 从已有DeviceOps+PerceiveTool创建（避免重复初始化设备）
- `dump(label)` — 截图+UI树感知+打印摘要
- `find_button(text, region)` — 多策略查找按钮（文本→类型→截图→比例坐标）
- `find_checkbox(region, expect_selected)` — 查找checkbox+验证状态
- `click_and_verify(coord, expected_page)` — 点击并验证
- `toggle_checkbox(coord, expect_selected)` — Toggle checkbox并验证（全选checkbox通过商品选中数推断状态）
- `verify_change(before_result)` — 对比操作前后变化（page_type/cart_badge/节点数20%阈值）
- `find_by_screenshot(description, region)` — 截图辅助定位
- `go_back()`, `swipe_up()`, `swipe_down()` — 导航
- `_safe_text(s)` — Windows GBK安全打印

**cart_ops.py**:
- `enter_cart(ops, pt)` — 进入购物车（文本搜索→TabBar排序→固定比例降级）
- `deselect_all_via_selectall(ops, pt)` — **关键**：通过全选checkbox toggle取消所有选中
- `select_cart_item(ops, pt, item_index)` — 取消全选后只选目标商品
- `enter_edit_mode(ops, pt)` — 进入编辑模式（UI树Button+位置 or 比例坐标）
- `exit_edit_mode(ops, pt)` — 退出编辑模式
- `delete_selected(ops, pt)` — 删除已选中商品+确认弹窗（最右侧Button+__Common__确认）
- `delete_cart_item(ops, pt, item_index)` — 完整删除流程（编辑→取消全选→选1个→删除→验证badge）
- `checkout(ops, pt)` — 结算流程（逐个勾选未选中商品+去结算Button+多轮验证结算页）
