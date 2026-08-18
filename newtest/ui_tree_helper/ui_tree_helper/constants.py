"""共享常量: 键码, 方向偏移, 应用名称映射, 弹窗文本列表"""

# ─────────────────────────────────────────────
# HarmonyOS 键码
# ─────────────────────────────────────────────
KEYCODE_BACK = 2
KEYCODE_HOME = 3
KEYCODE_RECENT = 10

# ─────────────────────────────────────────────
# 方向到坐标偏移映射 (用于 swipe)
# dx, dy: 方向对应的单位偏移
# ─────────────────────────────────────────────
DIRECTION_OFFSETS = {
    "up":    (0, -1),   # dy 为负
    "down":  (0,  1),   # dy 为正
    "left":  (-1, 0),   # dx 为负
    "right": (1,  0),   # dx 为正
}

# ─────────────────────────────────────────────
# 中文应用名 -> 英文类名映射 (单一来源)
# 合并自 flow/codegen.py 和 tools/create_test_case.py
# ─────────────────────────────────────────────
APP_CN_TO_EN = {
    "抖音": "Douyin",
    "淘宝": "Taobao",
    "微信": "WeChat",
    "京东": "JD",
    "美团": "Meituan",
    "拼多多": "Pinduoduo",
    "快手": "Kuaishou",
    "哔哩哔哩": "Bilibili",
    "小红书": "Xiaohongshu",
    "高德地图": "Amap",
    "百度地图": "BaiduMap",
    "QQ": "QQ",
    "微博": "Weibo",
    "支付宝": "Alipay",
    "今日头条": "Toutiao",
    "夸克": "Quark",
    "WPS": "WPS",
    "设置": "Settings",
    "相机": "Camera",
    "图库": "Gallery",
    "仿抖音": "Douyin",
    "仿微信": "WeChat",
    "华为商城": "VMall",
    "音乐": "Music",
    "视频": "Video",
    "浏览器": "Browser",
    "天气": "Weather",
    "计算器": "Calculator",
    "时钟": "Clock",
    "录音机": "Recorder",
    "备忘录": "Notepad",
    "日历": "Calendar",
    "文件管理": "FileManager",
    "主题": "Themes",
}

# ─────────────────────────────────────────────
# 弹窗关闭文本列表
# 合并自 actions.py 和 flow/player.py
# ─────────────────────────────────────────────
POPUP_ALLOW_TEXTS = ["始终允许", "仅使用期间允许", "允许"]
POPUP_DENY_TEXTS = [
    "拒绝", "以后再说", "取消", "知道了", "暂不", "仅充电",
    "同意", "确定", "关闭", "跳过", "不感兴趣", "残忍拒绝",
    "暂不升级", "不再提醒",
]

# ─────────────────────────────────────────────
# 回放标准化参数
# 回放时无论录制速度如何，滑动/快速滑动统一使用固定速度
# uitest uiInput velocity范围: 200~40000, 默认600
# ─────────────────────────────────────────────
PLAYBACK_SWIPE_VELOCITY = 10000   # swipe/fling 统一速度 (pixels/second)
PLAYBACK_FLING_STEP = 4           # fling 统一步长
PLAYBACK_SWIPE_DISTANCE_MULTIPLIER = 1  # 滑动距离倍数（1=与录制一致）
PLAYBACK_DEFAULT_INTERVAL = 2.0   # 事件间默认间隔(秒)，用于CSV无时间戳时
PLAYBACK_SCREEN_MAX = (1260, 2720) # 屏幕坐标上界
DEFAULT_SCREEN_SIZE = (1260, 2720)   # 默认屏幕分辨率（设备检测失败时回退）
