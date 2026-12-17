"""用临时数据运行离线回归。"""
import sys
import unittest
from pathlib import Path
folder=Path(__file__).resolve().parent
sys.path.insert(0,str(folder.parent))
if __name__=='__main__':
    tests=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(p.stem)
        for p in sorted(folder.glob('*回归.py')))
    if not tests.countTestCases():
        raise SystemExit('未找到测试')
    result=unittest.TextTestRunner(verbosity=1).run(tests)
    sys.exit(not result.wasSuccessful())
