def run(city: str) -> str:
    """查询指定城市当前天气（示例数据，替换成真实 API 即可）。"""
    fake_data = {"北京": "晴，28°C", "上海": "多云，26°C", "深圳": "雷阵雨，30°C"}
    return fake_data.get(city, f"没有 {city} 的天气数据（示例工具，仅内置几个城市）")
