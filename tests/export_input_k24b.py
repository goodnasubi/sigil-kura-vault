"""K24b: 書き出し読み取り（pending-show・audit-show）の入力失敗理由の切り分け（ADR 0019）を実バイナリで確かめる。
引数: kura-cli のパス。ダミーの鍵・状態だけを使う。一覧できない親の試験は、root がディレクトリの権限を無視するため非 root のときだけ行う
（root 実行ではスキップする。全量の非 root 実行は CI の必須チェックで担保する）。
決定: 親を一覧できず末尾の項目の種類を確かめられない（親が存在はするが開けない・一覧できない）→ input_dir_unreadable。
symlink（先が無いものを含む）・FIFO・ディレクトリ・不在・親が存在しない・64 MiB 超過 → bad_export_file のまま。形式・中身の語は変えない。"""
import os
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli = sys.argv[1]
NON_ROOT = os.geteuid() != 0
MAX = 64 * 1024 * 1024


def run(args, timeout=10):
    p = subprocess.run([cli, *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def tree(folder):
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        out[p.name] = (st.st_mode, body)
    return out


with TemporaryDirectory() as folder:
    d = Path(folder)
    key = d / "kek"
    key.write_bytes(os.urandom(32))
    key.chmod(0o600)
    state = d / "state"
    assert run(["init", state, key, 600])[1] == b"ok\n"
    w = d / "w"
    w.mkdir()
    good = {"pending-show": w / "pending.export", "audit-show": w / "audit.export"}
    assert run(["pending-export", state, key, good["pending-show"]])[1] == b"ok\n"
    assert run(["audit-export", state, key, good["audit-show"]])[1] == b"ok\n"
    normal = {c: run([c, p]) for c, p in good.items()}
    for c, (code, out, err) in normal.items():
        assert code == 0 and err == b"", (c, code, out, err)

    needles = [str(d).encode(), b"kek", good["pending-show"].name.encode(), good["audit-show"].name.encode()]

    def expect(command, path, reason, scan_dir=None):
        scan = scan_dir if scan_dir is not None else Path(path).parent
        before = tree(scan) if scan.is_dir() and os.access(scan, os.R_OK | os.X_OK) else None
        code, out, err = run([command, path])
        assert (code, out, err) == (1, f"rejected\n{reason}\n".encode(), b""), (command, str(path), reason, code, out, err)
        for n in needles:
            assert n not in out + err, (command, n)
        if before is not None:
            assert tree(scan) == before, (command, str(path))

    for command, ok in good.items():
        data = ok.read_bytes()
        # 1. 従来どおり bad_export_file: 不在・symlink（実体あり・先が無い）・FIFO・ディレクトリ
        expect(command, w / "absent", "bad_export_file")
        link = w / f"{command}.link"
        link.symlink_to(ok)
        expect(command, link, "bad_export_file")
        link.unlink()
        dangling = w / f"{command}.dangling"
        dangling.symlink_to(w / "nowhere")
        expect(command, dangling, "bad_export_file")
        dangling.unlink()
        fifo = w / f"{command}.fifo"
        os.mkfifo(fifo)
        expect(command, fifo, "bad_export_file")
        fifo.unlink()
        sub = w / f"{command}.dir"
        sub.mkdir()
        expect(command, sub, "bad_export_file")
        sub.rmdir()
        # 2. 64 MiB 超過（疎ファイル）
        big = w / f"{command}.big"
        with open(big, "wb") as f:
            f.truncate(MAX + 1)
        expect(command, big, "bad_export_file")
        big.unlink()
        # 3. 親ディレクトリの区別: 親が存在しない → bad_export_file。親が通常ファイル（存在するが一覧できない）→ input_dir_unreadable。親が一覧できて項目が無い → bad_export_file
        expect(command, d / "no-such-dir" / "x.export", "bad_export_file", scan_dir=d)
        expect(command, d / "no-such-dir" / "deeper" / "x.export", "bad_export_file", scan_dir=d)
        expect(command, key / "x.export", "input_dir_unreadable", scan_dir=d)         # 親 = 通常ファイル（鍵）
        expect(command, ok / "x.export", "input_dir_unreadable", scan_dir=d)          # 親 = 通常ファイル（書き出し）
        expect(command, w / "absent", "bad_export_file")
        # 4. 形式・中身の語は従来どおり
        bad = w / f"{command}.bad"
        for content, reason in [(data[:4] + b"2" + data[5:], "unknown_export"), (data[:-1], "bad_export"), (data + b"x", "bad_export"), (b"", "bad_export"), (b"KPEN", "bad_export")]:
            bad.write_bytes(content)
            expect(command, bad, reason)
        bad.unlink()
        # 5. パスの形の失敗は最優先で、ファイルに触れない（末尾 / ・..）。引数の数は usage
        for shape in (str(w) + "/", str(w / ".."), ".."):
            before = tree(w)
            code, out, err = run([command, shape])
            assert (code, out, err) == (1, b"rejected\nbad_export_file\n", b""), (command, shape, code, out)
            assert tree(w) == before
        for args in ([], [ok, ok]):
            assert run([command, *args]) == (2, b"usage\n", b""), (command, args)

    # 6. 正常系が変わらない（出力の同一）
    for c, p in good.items():
        assert run([c, p]) == normal[c]

    # 7. 非 root のみ: 親を一覧できない（検索権限だけある）→ input_dir_unreadable。中身が不正でも先に切り分ける。一覧できる親では従来の語
    if NON_ROOT:
        nolist = d / "nolist"
        nolist.mkdir()
        for command, ok in good.items():
            tag = command.split("-")[0]
            (nolist / f"{tag}.ok").write_bytes(ok.read_bytes())
            (nolist / f"{tag}.bad").write_bytes(b"not an export")
            (nolist / f"{tag}.link").symlink_to(ok)
            os.mkfifo(nolist / f"{tag}.fifo")
        before = tree(nolist)
        nolist.chmod(0o300)
        try:
            for command in good:
                tag = command.split("-")[0]
                for leaf in (f"{tag}.ok", f"{tag}.bad", f"{tag}.link", f"{tag}.fifo", f"{tag}.absent"):
                    expect(command, nolist / leaf, "input_dir_unreadable", scan_dir=d / "none")
        finally:
            nolist.chmod(0o700)
        assert tree(nolist) == before
        # 読める配置（一覧できる）に戻すと、同じ入力が従来の語で受理・拒否される
        for command, ok in good.items():
            tag = command.split("-")[0]
            assert run([command, nolist / f"{tag}.ok"]) == normal[command]
            expect(command, nolist / f"{tag}.bad", "unknown_export")
            expect(command, nolist / f"{tag}.link", "bad_export_file")
            expect(command, nolist / f"{tag}.fifo", "bad_export_file")
        # 親の親を一覧できなくても、親そのものを一覧できれば従来どおり
        outer = d / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True)
        (inner / "a.export").write_bytes(good["audit-show"].read_bytes())
        outer.chmod(0o100)
        try:
            assert run(["audit-show", inner / "a.export"]) == normal["audit-show"]
        finally:
            outer.chmod(0o700)
    else:
        print("skip: 一覧できない親の試験は非 root のときだけ行う")
print("ok: K24b")
