import json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("media_sorter.py")

class CLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.source = self.base / "source"
        self.event = self.source / "2025-10-02-示例晚霞"
        self.event.mkdir(parents=True)
        self.out = self.base / "output"
        (self.event / "a.jpg").write_bytes(b"photo fixture")
        (self.event / "a.xmp").write_bytes(b"sidecar fixture")
        (self.event / "orphan.xmp").write_bytes(b"leave me")
        (self.event / "b.mov").write_bytes(b"video fixture")
        (self.event / "private.txt").write_bytes(b"not media")

    def run_cli(self, *args, output=None):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.source),
                               "--output", str(output or self.out), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def test_preview_writes_nothing(self):
        r = self.run_cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["planned"], 3)
        self.assertFalse(self.out.exists())

    def test_copy_and_rerun(self):
        r = self.run_cli("--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["copied"], 3)
        project = "2025-10-02-器材待确认-示例晚霞"
        self.assertEqual((self.out / "图像" / project / "a.jpg").read_bytes(), b"photo fixture")
        self.assertTrue((self.out / "图像" / project / "a.xmp").is_file())
        self.assertTrue((self.out / "视频" / project / "b.mov").is_file())
        self.assertEqual(json.loads(self.run_cli("--apply").stdout)["identical"], 3)
        self.assertEqual(len(list(self.event.iterdir())), 5)

    def test_reject_nested_output(self):
        self.assertNotEqual(self.run_cli("--apply", output=self.source / "output").returncode, 0)
        self.assertFalse((self.source / "output").exists())

    def test_never_overwrite(self):
        project = self.out / "图像" / "2025-10-02-器材待确认-示例晚霞"
        project.mkdir(parents=True)
        target = project / "a.jpg"
        target.write_bytes(b"older image")
        self.assertEqual(self.run_cli("--apply").returncode, 0)
        self.assertEqual(target.read_bytes(), b"older image")
        self.assertEqual(sorted(x.read_bytes() for x in self.out.rglob("a.jpg")),
                         [b"older image", b"photo fixture"])
        self.assertEqual(json.loads(self.run_cli("--apply").stdout)["identical"], 3)
