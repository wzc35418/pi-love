#!/usr/bin/env python
"""运行 pi-love 算法参考实现的全部标准库测试。

用法（任意工作目录均可）：
    python prototype/algo_ref/run_tests.py
    python prototype/algo_ref/run_tests.py -v
退出码：0 = 全部通过；1 = 有失败 / 错误。
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

if __name__ == "__main__":
    verbosity = 2 if "-v" in sys.argv[1:] else 1
    loader = unittest.TestLoader()
    suite = loader.discover(os.path.join(HERE, "tests"), top_level_dir=HERE)
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
