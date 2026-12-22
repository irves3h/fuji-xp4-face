"""V1.9 独立调度依赖，接收外部检测函数和原有输入策略。"""

from collections import Counter
from tracking import Box, clamp, BASE_W, BASE_H, iou_at_least

WINDOW_SIZES = ((320, 240), (404, 303), (508, 381))


class CropWindow:
    """从 640×480 输入截取局部区域。"""

    def __init__(self, x, y, w, h):
        """按中心裁剪并限制边缘。"""
        self.box = Box(
            clamp(x - w // 2, 0, BASE_W - w), clamp(y - h // 2, 0, BASE_H - h), w, h
        )

    def to_global(self, b):
        """将裁剪区域原始像素坐标投回整幅。"""
        return Box(b.x + self.box.x, b.y + self.box.y, b.w, b.h)


class FixedInput:
    """默认保持输入不变，允许调用方替换。"""

    def current(self):
        """提供原图配置。"""
        return None

    def on_failure(self):
        """失败时保持原图。"""

    def on_success(self):
        """命中时保持原图。"""


class FaceConfirm:
    """相邻框交并比达到四成后确认，允许两次缺失。"""

    def __init__(self):
        """重置候选。"""
        self.last = None
        self.miss = 0

    def feed(self, b):
        """记录最近的实际检测结果。"""
        if b is None:
            self.miss += 1
            if self.miss > 2:
                self.last = None
            return False
        ok = self.last is not None and iou_at_least(self.last, b, 2, 5)
        self.last, self.miss = b, 0
        return ok


class ConditionalScheduler:
    """V1.9 所需的最小调度接口。"""

    def __init__(self, detector, confirm, input_policy=None, eye_budget=1):
        """保存检测器和本地状态。"""
        self._call = detector
        self.confirm = confirm
        self.input = input_policy or FixedInput()
        self.stats = Counter()
        self.prior = None
        self.prior_vel = (0, 0)
        self.prior_confirmed = False
        self.miss_streak = 0
        self.eye_budget = eye_budget


def eye_search_plan(face, budget):
    """单次原厂脸内眼搜索。"""
    return [face] if budget else []
