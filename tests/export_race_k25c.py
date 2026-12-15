"""K25c: 書き出し読み取り（pending-show・audit-show）の競合の観察試験（ADR 0020 決定 4。ベストエフォート）を実バイナリで確かめる。
引数: kura-cli のパス。ダミーの鍵・状態だけを使う。
置き場の 1 つのパスで、通常ファイルとディレクトリを rename で入れ替え続けながら、各コマンドを 100 回ずつ実行する。
結果は「正常な出力」か「rejected と bad_export_file」のどちらかに限られ、異常終了・別の語・部分的な出力・ダミーのパスや内容の出力が現れない。
置き場は、入れ替えを止めて元に戻した後、実行の前と同一であること。
FIFO への差し替えは含めない（open が止まる性質上、試験が止まる。ADR 0020 決定 2・4）。"""
import os
import stat
import subprocess
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

cli = sys.argv[1]
ROUNDS = 100


def run(args, timeout=10):
    p = subprocess.run([cli, *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def tree(folder):
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        body = p.read_bytes() if stat.S_ISREG(st.st_mode) else None
        out[p.name] = (st.st_mode, body)
    return out


with TemporaryDirectory() as folder:
    d = Path(folder)
    key = d / "kek"
    key.write_bytes(os.urandom(32))
    key.chmod(0o600)
    state = d / "state"
    assert run(["init", state, key, 600])[1] == b"ok\n"
    w = d / "w"       # 読み取る置き場
    h = d / "h"       # 入れ替えの退避先（置き場の外）
    w.mkdir()
    h.mkdir()
    good = {"pending-show": w / "pending.export", "audit-show": w / "audit.export"}
    assert run(["pending-export", state, key, good["pending-show"]])[1] == b"ok\n"
    assert run(["audit-export", state, key, good["audit-show"]])[1] == b"ok\n"
    normal = {c: run([c, p]) for c, p in good.items()}
    for c, (code, out, err) in normal.items():
        assert code == 0 and err == b"" and out, (c, code, out, err)
    rejected = (1, b"rejected\nbad_export_file\n", b"")
    needles = [str(d).encode(), b"kek", b"pending.export", b"audit.export"]
    before = tree(w)

    for command, target in good.items():
        hold_file = h / "file"
        hold_dir = h / "dir"
        hold_dir.mkdir()
        stop = threading.Event()
        errors = []

        def swapper():
            # 通常ファイル → （不在の一瞬）→ ディレクトリ → （不在の一瞬）→ 通常ファイル の順に入れ替え続ける。
            try:
                while not stop.is_set():
                    os.rename(target, hold_file)
                    os.rename(hold_dir, target)
                    os.rename(target, hold_dir)
                    os.rename(hold_file, target)
            except Exception as e:  # 試験の仕掛けの失敗（入れ替えの途中で止まる）
                errors.append(repr(e))

        t = threading.Thread(target=swapper)
        t.start()
        seen = {"normal": 0, "rejected": 0}
        try:
            for i in range(ROUNDS):
                res = run([command, target])
                for n in needles:
                    assert n not in res[1] + res[2], (command, i, n)
                if res == normal[command]:
                    seen["normal"] += 1
                elif res == rejected:
                    seen["rejected"] += 1
                else:
                    raise AssertionError((command, i, res))
        finally:
            stop.set()
            t.join()
        assert not errors, errors
        # 入れ替えを止めた後、通常ファイルが置き場に戻っていること（途中で止まっていれば元に戻す）。
        if not target.exists() or target.is_dir():
            if target.is_dir():
                os.rename(target, hold_dir)
            if hold_file.exists():
                os.rename(hold_file, target)
        if hold_dir.exists() and not any(hold_dir.iterdir()):
            hold_dir.rmdir()
        assert seen["normal"] + seen["rejected"] == ROUNDS
        print("%s: 正常 %d 回・rejected %d 回（%d 回）" % (command, seen["normal"], seen["rejected"], ROUNDS))
    assert tree(w) == before, "置き場が実行の前後で同一でない"
    for c, p in good.items():
        assert run([c, p]) == normal[c], c
print("ok: 競合の観察（ディレクトリとの入れ替え）で結果が限られる")
