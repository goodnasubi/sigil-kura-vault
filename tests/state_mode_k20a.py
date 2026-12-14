"""K20a: 既存の状態像ファイルの権限 0600 の強制（人間側 CLI の全コマンド・常駐サーバー起動）を実バイナリで確かめる。
引数: kura-server のパス、kura-cli のパス。ダミーの秘密だけを使う。"""
import hashlib
import os
import re
import stat
import subprocess
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

server, cli = sys.argv[1], sys.argv[2]
repo = Path(__file__).resolve().parent.parent


def run_cli(args, stdin=b"", timeout=30):
    return subprocess.run([cli, *map(str, args)], input=stdin, capture_output=True, timeout=timeout)


def tree(folder):
    """ディレクトリ直下の全項目（ロックファイルを含む）の名前・権限・内容。"""
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        try:
            body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        except PermissionError:       # 読めない状態像（0200 など）は内容を比べられない（権限は st_mode で比べる）
            body = None
        out[p.name] = (st.st_mode, body)
    return out


def start(state, key, reg, app, timeout=10):
    proc = subprocess.Popen([server, state, key, reg, app, "127.0.0.1", "0"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    expired = []
    timer = threading.Timer(timeout, lambda: (expired.append(True), proc.kill()))
    timer.start()
    try:
        first = proc.stdout.readline()
        if first == b"listening\n":
            port = int(proc.stdout.readline())
            timer.cancel()
            return "listening", port, proc
        out = proc.stdout.read()
        err = proc.stderr.read()
        proc.wait(timeout=timeout)
        assert not expired, ("サーバーが期限内に起動の結果を出さなかった", first + out, err)
        return proc.returncode, first + out, err
    except BaseException:
        proc.kill()
        proc.wait(timeout=10)
        raise
    finally:
        timer.cancel()
        if expired and proc.poll() is None:
            proc.kill()


def stop(proc):
    proc.terminate()
    proc.wait(timeout=10)


def reject_cli(proc, reason, needles):
    assert proc.returncode == 1 and proc.stdout == f"rejected\n{reason}\n".encode() and proc.stderr == b"", proc
    assert all(n not in proc.stdout + proc.stderr for n in needles), proc


def reject_server(result, reason, needles):
    code, out, err = result
    assert code == 1 and out == f"rejected\n{reason}\n".encode() and err == b"", result   # 待ち受け前に、理由の語だけで終了する
    assert all(n not in out and n not in err for n in needles), result


with TemporaryDirectory() as folder:
    d = Path(folder)
    work = d / "w"
    work.mkdir()
    state, key = work / "state", work / "kek"
    reg, app = work / "reg", work / "app"
    sk, pub, cp = work / "sign.key", work / "sign.pub", work / "gate.cp"
    key.write_bytes(os.urandom(32))
    sk.write_bytes(os.urandom(32))
    reg.write_bytes(b"dummy-k20a-reg-" + b"1" * 17)
    app.write_bytes(b"dummy-k20a-app-" + b"2" * 17)
    for p in (key, sk, reg, app):
        p.chmod(0o600)
    secret_value = "DUMMY-k20a-secret-0001"
    assert run_cli(["init", state, key, 600]).stdout == b"ok\n"
    assert stat.S_IMODE(state.stat().st_mode) == 0o600           # 新しく作る状態像は従来どおり 0600
    assert run_cli(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"
    spec = "".join(f"{v}\n" for v in ["pay", 1, "127.0.0.1:9", "POST", "/v1/pay", "api/a", 5, "yes"])
    assert run_cli(["register", state, key], stdin=spec.encode()).stdout == b"ok\n"
    assert run_cli(["call", state, key, "agent1", "pay", "127.0.0.1:9", "POST", "/v1/pay"], stdin=b"x=1\n").stdout.startswith(b"ok")
    assert run_cli(["checkpoint", "pubkey", sk, pub]).stdout == b"ok\n"
    assert run_cli(["checkpoint", "issue", state, key, sk, "gate", cp]).returncode == 0
    backup = work / "backup.bin"
    assert run_cli(["backup", state, key, backup]).stdout == b"ok\n"
    newkey, newsk = work / "newkey", work / "newsk"
    newkey.write_bytes(os.urandom(32))
    newsk.write_bytes(os.urandom(32))
    for p in (newkey, newsk):
        p.chmod(0o600)

    needles = [secret_value.encode(), key.read_bytes(), sk.read_bytes(), reg.read_bytes(), app.read_bytes(), b"DUMMY-k20a"]
    needles += [hashlib.sha256(x.read_bytes()).hexdigest().encode() for x in (key, reg, app)]

    # 既存の状態像を読む人間側 CLI の全コマンド（ADR 0015 の一覧。入口の共通検査 guard_state を通る）
    def commands(s):
        return {
            "put": (["put", s, key, "api/b"], b"DUMMY-k20a-other\n"),
            "register": (["register", s, key], spec.replace("pay", "pay2", 1).encode()),
            "call": (["call", s, key, "agent1", "pay", "127.0.0.1:9", "POST", "/v1/pay"], b"x=2\n"),
            "requests": (["requests", s, key], b""),
            "inventory": (["inventory", s, key], b""),
            "status": (["status", s, key, 1], b""),
            "decide": (["decide", s, key, 1, "allow", "alice"], b""),
            "audit": (["audit", s, key], b""),
            "backup": (["backup", s, key, work / "out.bak"], b""),
            "audit-export": (["audit-export", s, key, work / "out.aex"], b""),
            "pending-export": (["pending-export", s, key, work / "out.pex"], b""),
            "rotate-kek": (["rotate-kek", s, key, newkey], b""),
            "rotate-credentials": (["rotate-credentials", s, key, reg, work / "newreg", app, work / "newapp"], b""),
            "rotate-signing-key": (["rotate-signing-key", s, key, sk, newsk, work / "new.pub"], b""),
            "checkpoint issue": (["checkpoint", "issue", s, key, sk, "gate", work / "out.cp"], b""),
            "checkpoint verify": (["checkpoint", "verify", s, key, pub, "gate", cp], b""),
        }

    audit_before = run_cli(["audit", state, key]).stdout
    inventory_before = run_cli(["inventory", state, key]).stdout
    state_bytes = state.read_bytes()
    base_tree = tree(work)

    # 権限が 0600 でない状態像は state_file_mode で拒否される。副作用は何も無い（ロックファイル・書き出し先も増えず、前後で同一）
    for mode in (0o644, 0o400, 0o640, 0o666, 0o620, 0o700):
        state.chmod(mode)
        before = tree(work)
        for name, (args, stdin) in commands(state).items():
            proc = run_cli(args, stdin=stdin)
            reject_cli(proc, "state_file_mode", needles)
        assert tree(work) == before, oct(mode)
        reject_server(start(state, key, reg, app), "state_file_mode", needles)
        assert tree(work) == before, oct(mode)             # サーバーはロック取得・待ち受けの前に拒否する
        assert state.read_bytes() == state_bytes
    state.chmod(0o600)
    assert tree(work) == base_tree

    # 非 root で読み取れない状態像（0200・0000）は、入口で従来の読み込みの失敗の語 io で拒否する（フェイルオープンにも、
    # ロック取得後の拒否にもしない）。ロックファイルが無い場合・緩い権限（0644）で既存の場合の両方で、ロックは作られず、権限も変わらない
    if os.geteuid() != 0:
        lock = work / ".state.lock"
        for mode in (0o200, 0o000):
            for pre_lock in (False, True):
                state.chmod(0o600)
                lock.unlink(missing_ok=True)
                if pre_lock:
                    lock.write_bytes(b"")
                    lock.chmod(0o644)
                state.chmod(mode)
                before = tree(work)
                for name, (args, stdin) in commands(state).items():
                    reject_cli(run_cli(args, stdin=stdin), "io", needles)
                reject_server(start(state, key, reg, app), "io", needles)
                assert tree(work) == before, (oct(mode), pre_lock)
                assert lock.exists() == pre_lock and (not pre_lock or stat.S_IMODE(lock.stat().st_mode) == 0o644)
        state.chmod(0o600)
        lock.unlink(missing_ok=True)
        assert state.read_bytes() == state_bytes

    # バックアップ像（restore・backup-verify の入力）は対象外（ADR 0015 の限界）。0644 でも従来どおり検証できる
    for mode in (0o644, 0o400):
        backup.chmod(mode)
        assert run_cli(["backup-verify", backup, key]).stdout == b"ok\n"
    backup.chmod(0o600)

    # 権限が正しければ従来どおり動く（読み取り系・書き込み系・サーバー）
    assert run_cli(["audit", state, key]).stdout == audit_before
    assert run_cli(["inventory", state, key]).stdout == inventory_before
    assert run_cli(["requests", state, key]).returncode == 0
    assert run_cli(["checkpoint", "verify", state, key, pub, "gate", cp]).stdout.startswith(b"ok\nverified")
    assert run_cli(["backup", state, key, work / "again.bak"]).stdout == b"ok\n"
    assert run_cli(["restore", backup, key, work / "restored"]).stdout == b"ok\n"
    assert stat.S_IMODE((work / "restored").stat().st_mode) == 0o600
    result = start(state, key, reg, app)
    assert result[0] == "listening" and result[1] > 0, result
    stop(result[2])
    assert run_cli(["put", state, key, "api/c"], stdin=b"DUMMY-k20a-third\n").stdout == b"ok\n"      # 書き込み系も 0600 の状態像なら成功
    assert stat.S_IMODE(state.stat().st_mode) == 0o600

    # symlink の状態像は、先が 0644 でも従来どおり symlink_refused（権限の理由より先に拒否する）
    loose = work / "loose"
    loose.write_bytes(state.read_bytes())
    loose.chmod(0o644)
    link = work / "state.link"
    link.symlink_to(loose)
    reject_cli(run_cli(["inventory", link, key]), "symlink_refused", needles)
    reject_server(start(link, key, reg, app), "symlink_refused", needles)
    link.unlink()
    reject_cli(run_cli(["inventory", loose, key]), "state_file_mode", needles)
    loose.unlink()

    # 状態像が存在しない・通常ファイルでない場合は、従来の検査に任せる（理由の語は変えない）
    assert run_cli(["inventory", work / "nostate", key]).stdout.startswith(b"rejected\n")
    assert b"state_file_mode" not in run_cli(["inventory", work / "nostate", key]).stdout

    # 親ディレクトリを一覧できない状態像は、権限の検査より前に input_dir_unreadable（非 root のみ）
    if os.geteuid() != 0:
        nolist = d / "nolist"
        nolist.mkdir()
        (nolist / "state").write_bytes(state.read_bytes())
        (nolist / "state").chmod(0o644)
        nolist.chmod(0o300)
        try:
            reject_cli(run_cli(["inventory", nolist / "state", key]), "input_dir_unreadable", needles)
            reject_server(start(nolist / "state", key, reg, app), "input_dir_unreadable", needles)
        finally:
            nolist.chmod(0o700)

    # エージェント向けクライアントには新しい経路が無く、公開コマンドは変わっていない
    for source in ("client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"state_file_mode|guard_state", text), source
    client = (repo / "kura" / "client.sigil").read_text(encoding="utf-8")
    assert sorted(re.findall(r'^  if cmd == "([a-z]*)" \{$', client, re.M)) == ["audit", "call", "requests", "status"]
print("K20a state file mode ok")
