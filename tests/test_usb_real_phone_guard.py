"""rc188：USB 连接的实体手机（型号不在品牌清单里）绝不能被当成模拟器。"""
import unittest

from 模块.ADB设备操作类 import ADB设备信息, 解析ADB设备列表


class USB实体手机拦截测试(unittest.TestCase):
    def test_荣耀HEY_W09走USB时判为实体设备(self):
        设备 = ADB设备信息(
            "ALNYUN3322G01202", "device",
            "usb:17825792X product:HEY-W09 model:HEY_W09 device:HNHEY-Q transport_id:2",
        )
        self.assertTrue(设备.疑似实体设备)

    def test_无usb描述的硬件序列号也判为实体设备(self):
        self.assertTrue(ADB设备信息("AE6RUT5303001758", "device", "").疑似实体设备)

    def test_模拟器序列号不受影响(self):
        for 序列号, 描述 in (
            ("emulator-5554", "product:p3sxxx model:SM_G998B device:p3s transport_id:1"),
            ("127.0.0.1:16384", "product:a55x model:SM_A5560"),
            ("127.0.0.1:5555", "product:vbox86p model:ASUS_Z01QD"),
        ):
            with self.subTest(序列号=序列号):
                self.assertFalse(ADB设备信息(序列号, "device", 描述).疑似实体设备)

    def test_实拍设备列表只剩模拟器可选(self):
        列表 = 解析ADB设备列表(
            "List of devices attached\n"
            "ALNYUN3322G01202       device usb:17825792X product:HEY-W09 model:HEY_W09 device:HNHEY-Q transport_id:2\n"
            "emulator-5554          device product:p3sxxx model:SM_G998B device:p3s transport_id:1\n"
        )
        可选 = [设备.序列号 for 设备 in 列表 if not 设备.疑似实体设备]
        self.assertEqual(可选, ["emulator-5554"])


if __name__ == "__main__":
    unittest.main()
