"""Open in Darktable: the script it gives Darktable clears rejected photos whose files are gone. Runs with a stand-in for Darktable."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import PipelineScript_Photo_OpenRootDarktable as tool  # noqa: E402

LUA = shutil.which("lua") or shutil.which("lua5.4")
STAND_IN = """
local function film(path, images)
  local f = {path = path}
  for i, one in ipairs(images) do
    f[i] = {filename = one[1], rating = one[2], delete = function(self) print('cleared ' .. self.filename) end}
  end
  return f
end
package.preload['darktable'] = function() return {
  films = {film('I:/Other', {{'A.NEF', -1}}), film(ROOT, {
    {'A.NEF', -1}, {'B.NEF', -1}, {'B.JPG', 1}, {'C.NEF', 1}, {'D.NEF', -1}, {'\\u{e9}.NEF', -1}})},
  register_event = function() end, print_error = print,
  database = {import = function(root) print('import') end}} end
"""


@pytest.mark.skipif(LUA is None, reason="needs Lua")
def test_only_rejected_photos_that_are_gone_are_cleared(tmp_path):
    root = tmp_path / "RAW [x]"
    root.mkdir()
    (root / "d.nef").write_text("still here")
    script = tool.write_lua_script(root, tmp_path / "open.lua")
    (tmp_path / "all.lua").write_text(f"ROOT = [==[{root}/]==]\n{STAND_IN}\ndofile([==[{script}]==])", encoding="utf-8")
    done = subprocess.run([LUA, str(tmp_path / "all.lua")], capture_output=True, text=True)
    assert done.stdout.split("\n") == ["cleared A.NEF", "cleared B.NEF", "cleared B.JPG", "import", ""], done.stderr
