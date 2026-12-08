import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="sh_test_"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "STORAGE_DIR": str(_tmp / "storage"),
    "ASR_BACKEND": "mock",
    "MOCK_ASR_TEXT": ("كنا يهال نروح مع أبوي لسوق القيصرية كل صباح، وفي موسم الصرام نطلع للنخل "
                      "ونجمع الخلاص والرزيز. هذا كان سنة 1375 قبل ما تتغير الدنيا، والمطوع يعلمنا في الكتاتيب."),
    "RUN_WORKER": "false",
    "LLM_BACKEND": "off",
    "LLM_BASE_URL": "",
    "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
})

FIXTURES = Path(__file__).parent / "fixtures"
