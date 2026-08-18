# current_test 宿主工程代码指南

> ⚠️ **本文档描述的是宿主 current_test（内存性能测试框架）的结构，不是本 newtest 插件工程。**
> 本 newtest 工程的结构见 `AGENTS.md` + `docs/debug_knowledge.md` + `DEFECTS_AND_FIXES_5_DEPLOY.md`。
> 本文档作为对接宿主时的参考保留在此。

## 项目概述（current_test）

这是一个专注于HarmonyOS系统内存性能测试的自动化测试框架，基于Hypium测试框架开发，主要用于监控和分析第三方应用的内存使用情况，包括动态内存、静态内存、负载压力测试等。

## 项目结构

```
current_test/
├── main_dynamicMem.py          # 动态内存测试主入口
├── main_staticMem.py           # 静态内存测试主入口
├── main_heavy_load.py          # 负载压力测试主入口
├── main_mem.py                 # 常规内存测试入口
├── main_cpu.py                 # CPU测试入口
├── main_camera.py              # 相机性能测试入口
├── catch_app_mem_info.py       # 应用内存信息采集核心模块
├── catch_app_mem_info_debug.py # 内存信息采集调试版本
├── catch_app_mem_info_by_app.py # 按应用采集内存信息
├── testing_dfx_file.py         # DFX测试文件
├── hypium_api_5.1.3.17.md      # Hypium API文档
├── aw/                         # 自动化工具包
│   ├── utils/                  # 工具函数
│   │   ├── getmeninfo.py       # 内存信息获取
│   │   ├── get_simpleperf.py   # 性能分析工具
│   │   └── freq_distributions.py # 频率分布分析
│   ├── Scebarios/              # 测试场景
│   │   ├── lanucherutils.py    # 桌面工具
│   │   ├── wechatutils.py      # 微信工具
│   │   ├── TikTokutils.py      # 抖音工具
│   │   └── settingsutils.py    # 设置工具
│   └── meminfo/                # 内存信息处理
├── testcase/                   # 测试用例
│   └── case/                   # 应用测试用例
│       ├── aiqiyi/            # 爱奇艺测试用例
│       ├── dingding/          # 钉钉测试用例
│       ├── qimao/             # 七猫小说测试用例
│       ├── xianyu/            # 闲鱼测试用例
│       └── kugou_music/       # 酷狗音乐测试用例
├── config/                     # 配置文件目录
│   ├── testCaseList.xlsx       # 测试用例列表
│   ├── package_name.json       # 包名映射配置
│   ├── heavy_load_config.json  # 负载测试配置
│   ├── user_config.xml         # 用户配置
│   └── MemDataList.json        # 内存数据列表
├── resource/                   # 资源文件
├── Doc/                        # 文档目录
│   └── 性能常用hypuim接口文档说明.md
└── README.md                   # 项目说明
```

## 核心功能模块

### 1. 内存信息采集模块 (`catch_app_mem_info.py`)

**功能**：实时采集HarmonyOS应用的内存使用信息，进行详细的内存分析

**核心功能**：
- 应用进程内存信息采集
- 系统级内存监控
- DMA内存数据解析
- GPU内存分析
- 内存数据统计和汇总

**主要类和函数**：
- `SingleAppMemParser`：单应用内存解析器
- `_single_app_hidumper_mem()`：单个应用内存信息采集
- `_process_hidumper_mem()`：进程级内存信息处理
- `_calculate_dma_detail()`：DMA内存详细计算
- `_calculate_gpu_detail()`：GPU内存详细分析

**支持的内存类型**：
- 匿名页 (anon)
- 文件页 (file)
- GPU内存 (GL)
- DMA内存
- 堆内存
- 栈内存
- 共享内存

### 2. 动态内存测试 (`main_dynamicMem.py`)

**功能**：执行动态内存场景测试，主要用于相机应用的内存性能评估

**测试场景**：
- 前置摄像头测试 (PreCamera1/3/5)
- 后置摄像头测试 (RearCamera1/3/5)
- 人像模式测试 (PrePortrait/RearPortrait)
- 专业模式测试 (ProMode)
- 视频录制测试 (FHD30Video/FHD60Video/4K30Video/4K60Video)
- 特殊模式测试 (NightView/LightPainting/Panorama等)

**使用方法**：
```python
python main_dynamicMem.py
```

### 3. 负载压力测试 (`main_heavy_load.py`)

**功能**：执行高负载场景下的内存压力测试

**特性**：
- 支持超时检测
- 进程卡死监控
- 自动电池电量检查
- 视频录制功能
- 日志记录和上传

**使用方法**：
```python
python main_heavy_load.py
```

### 4. 静态内存测试 (`main_staticMem.py`)

**功能**：执行静态内存分配和释放测试

### 5. 工具函数模块 (`aw/utils/`)

#### 内存信息获取 (`getmeninfo.py`)
- `getMeminfo()`：获取系统内存信息
- `getVmstat()`：获取虚拟内存统计信息
- `GetMemory`：内存信息采集线程类

#### 性能分析 (`get_simpleperf.py`)
- 集成simpleperf性能分析工具
- CPU性能数据采集和分析
- 函数调用栈分析

### 6. 测试用例模块 (`testcase/case/`)

**支持的第三方应用**：
- 爱奇艺
- 钉钉
- 七猫免费小说
- 闲鱼
- 酷狗音乐
- 微信
- 抖音
- QQ

**用例示例**（爱奇艺）：
```python
class IQIYIBrowsingHomePageVideoAndPlaying(ModelBase):
    def execute(self):
        # 1.冷启动爱奇艺
        # 2.上滑5次
        # 3.下滑5次
        # 4.点击第一个视频播放
        # 5.返回操作
```

## 配置文件说明

### 包名映射 (`package_name.json`)

**功能**：维护测试用例名称与应用包名的映射关系

**格式**：
```json
{
  "single": {
    "PerformanceDynamic_weixin_0010": "com.tencent.wechat",
    "PerformanceDynamic_aiqiyi_0010": "com.qiyi.video.hmy"
  },
  "double": {
    "PerformanceDynamic_weixin_0010": "com.tencent.mm"
  }
}
```

### 测试用例列表 (`testCaseList.xlsx`)

**内容**：定义要执行的测试用例、运行标志、包名等配置

### 用户配置 (`user_config.xml`)

**用途**：用户自定义配置，如设备SN、测试路径等

### 负载配置 (`heavy_load_config.json`)

```json
{
  "record_video_sn": "None",
  "record_video_type": "testsuite",
  "pass_log_backup": true,
  "fail_log_backup": true
}
```

## Hypium框架集成

项目基于Hypium 5.1.3.17版本开发，主要使用的接口：

### 应用管理
- `driver.start_app(package_name)`：启动应用
- `driver.stop_app(package_name)`：停止应用
- `driver.find_component(BY)`：查找控件

### 界面操作
- `Launcher.find_app(driver, app_name)`：在桌面查找应用
- `Launcher.go_home(driver)`：返回桌面
- `driver.touch(target)`：点击操作
- `driver.swipe(direction)`：滑动操作

### 性能监控
- `hypium.advance.perf.perf_monitor.watch()`：性能监控
- `hypium.advance.perf.tag.SceneType`：场景类型标记

## 使用指南

### 环境准备

1. **Python环境**：Python 3.7+
2. **依赖安装**：
```bash
pip install hypium openpyxl pandas
```

3. **设备准备**：
   - HarmonyOS设备连接
   - Hudson命令行工具(hdc)配置
   - 设备权限配置

### 基本使用

#### 1. 动态内存测试
```bash
python main_dynamicMem.py
```

#### 2. 负载压力测试
```bash
python main_heavy_load.py
```

#### 3. 应用内存监控
```bash
python catch_app_mem_info.py
```

#### 4. 单个应用测试
```bash
# 使用Hypium框架执行单个测试用例
python -m xdevice run -l PerformanceDynamic_Camera_PreCamera1.py -rp ./reports/
```

### 自定义测试用例

1. **创建测试用例文件**：在`testcase/case/`目录下创建新的测试文件
2. **继承模型基类**：继承自`ModelBase`
3. **实现测试逻辑**：实现`setup()`和`execute()`方法
4. **配置包名映射**：在`package_name.json`中添加应用包名

示例：
```python
from hypium import BY
from hypium.advance.perf.model_base import ModelBase

class MyTest(ModelBase):
    def __init__(self, driver, case_id):
        ModelBase.__init__(self, driver, case_id)
        self.set_case_pkg("com.example.app")
    
    def setup(self):
        self.driver.stop_app("com.example.app")
        self.driver.go_home()
    
    @ModelBase.scene_recover
    def execute(self):
        tag = self.create_tag("冷启动应用", SceneType.COLD_START, wait_time=5)
        pos = self.driver.find_app_in_launcher("我的应用")
        self.driver.touch_perf(pos, tag=tag)
        # 测试逻辑...
```

## 输出结果

测试执行完成后，会在`reports/`目录下生成以下文件：

```
reports/
├── timestamp/
│   ├── details/              # 详细测试结果
│   ├── log/                  # 日志文件
│   ├── meminfo/              # 内存信息采集结果
│   │   ├── hidumper_mem/     # hidumper内存数据
│   │   └── smaps/           # smaps内存映射数据
│   ├── operationRecord.txt   # 操作记录
│   └── result.json           # 测试结果汇总
└── app_memview_out.xlsx      # 内存分析Excel报告
```

## 内存分析报告

生成的Excel报告包含以下表格：

### 1. memory_app_detail_info
详细的内存使用信息，包含：
- 实时时间戳
- 应用进程信息
- 总内存值
- 匿名页/文件页/GPU/DMA等详细分类
- 内存文件路径

### 2. memory_app_info
内存统计汇总，包含：
- 匿名页均值/峰值
- 文件页均值/峰值
- GPU均值/峰值
- 内存均值/峰值
- 冷启申请值
- 后台回收值等

## 注意事项

1. **设备兼容性**：确保HarmonyOS版本与Hypium框架版本匹配
2. **权限配置**：测试应用需要获取相应的设备权限
3. **资源限制**：确保设备有足够的存储空间保存测试结果
4. **网络配置**：日志上传功能需要配置正确的网络参数
5. **电池维护**：长时间测试建议连接充电器

## 常见问题

### Q1: 设备连接失败
**A**: 检查hdc工具是否安装正确，使用`hdc list targets`验证设备连接

### Q2: 内存采集线程异常
**A**: 检查设备权限，确保应用有读取内存信息的权限

### Q3: 测试结果文件缺失
**A**: 检查磁盘空间，确保`reports/`目录有写入权限

### Q4: Hypium版本兼容性
**A**: 当前项目基于Hypium 5.1.3.17开发，建议使用相同版本

## 技术支持

- **Hypium框架文档**：参考`hypium_api_5.1.3.17.md`
- **接口文档**：参考`Doc/性能常用hypuim接口文档说明.md`
- **包名配置**：维护`config/package_name.json`

## 项目特征

- **专业化**：专注HarmonyOS内存性能测试
- **自动化**：基于Hypium框架的全自动化测试
- **数据化**：详细的内存数据采集和分析
- **标准化**：标准化的测试用例和报告格式
- **可扩展**：支持自定义测试用例和应用添加

## 适用场景

1. **应用性能评估**：评估第三方应用的内存使用情况
2. **内存泄漏检测**：通过长时间监控发现内存问题
3. **性能基准测试**：建立应用的性能基准线
4. **系统优化**：为系统内存管理优化提供数据支持
5. **质量保障**：应用发布前的内存性能验证

---

**最后更新**：2026年7月14日
**框架版本**：Hypium 5.1.3.17
**项目类型**：HarmonyOS性能测试框架