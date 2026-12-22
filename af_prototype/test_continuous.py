"""连续对焦、半按和重捕回归。"""

from tracking import Box, FaceObs, EyeObs
from continuous import Continuous
import unittest


def obs(x):
    """构造同一张脸的两个实测眼点。"""
    return [FaceObs(Box(x, 150, 120, 150))], [
        EyeObs(Box(x + 26, 205, 20, 10), "L"),
        EyeObs(Box(x + 74, 205, 20, 10), "R"),
    ]


class TestContinuous(unittest.TestCase):
    """跟踪层输出和授权分开检查。"""

    def test_motion(self):
        """AF-C 先按下再来人及移动跟随。"""
        for speed in (2, 5, 8):
            l = Continuous()
            for i in range(40):
                x = 50 + speed * i
                s = l.step(*obs(x), True, ms=i * 50)[0]
                self.assertTrue(s["drive_new_focus"])
                if i >= 5:
                    self.assertLessEqual(abs(s["eyes"]["L"]["center"][0] - x - 36), 1)

    def test_change(self):
        """半按连续换人，旧目标让位。"""
        l = Continuous()
        for i in range(6):
            a = l.step(*obs(50), i >= 4, ms=i * 100)[0]
        b = l.step(*obs(380), True, ms=600)
        self.assertEqual(len(b), 1)
        self.assertNotEqual(a["tid"], b[0]["tid"])
        self.assertTrue(b[0]["drive_new_focus"])
        self.assertEqual(len(l.tracks), 1)

    def test_expiry(self):
        """用实际时间限制预测显示和旧轨迹寿命。"""
        l = Continuous()
        for ms in (0, 60, 120):
            l.step(*obs(50), ms=ms)
        s = l.step([], [], True, ms=220)[0]
        self.assertFalse(s["drive_new_focus"])
        self.assertFalse(l.step([], [], True, ms=260))
        self.assertTrue(l.tracks)
        l.step([], [], True, ms=580)
        self.assertFalse(l.tracks)

    def test_toggle(self):
        """关闭后立即重开及 AF-S 合焦锁定。"""
        l = Continuous()
        s = l.step(*obs(50), True, ms=0, mode="AF-S", locked=True)[0]
        self.assertFalse(s["drive_new_focus"])
        self.assertFalse(any(v["drive_new_focus"] for v in s["eyes"].values()))
        l.step([], [], ms=50, enabled=False)
        self.assertFalse(l.tracks)
        self.assertTrue(l.step(*obs(380), True, ms=80)[0]["drive_new_focus"])

    def test_rescue(self):
        """单眼离群首帧保留但不拉焦；第二次连续出现才允许更新。"""
        l = Continuous()
        f = [FaceObs(Box(292, 160, 33, 33))]
        for i, x in enumerate((307, 307, 317, 317)):
            s = l.step(
                f,
                [EyeObs(Box(x - 2, 166 if x == 317 else 171, 5, 2), "R")],
                True,
                ms=100 * i,
            )[0]
            self.assertEqual(s["drive_new_focus"], i != 2)

            if i == 2:
                self.assertEqual(s["eyes"]["R"]["center"], (307, 172))
                self.assertEqual(s["eyes"]["R"]["observed"], (317, 167))

    def test_switch(self):
        """切景丢弃预测，半按不冻结新眼点。"""
        l = Continuous()
        for i in range(3):
            l.step(*obs(50), ms=100 * i)
        self.assertFalse(l.step([], [], True, ms=300, cut=True))
        self.assertTrue(l.step(*obs(180), True, ms=400))
