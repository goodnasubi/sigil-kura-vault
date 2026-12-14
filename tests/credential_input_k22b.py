"""K22b: 登録資格・承認資格ファイル入力の失敗理由の切り分け（ADR 0017）を実バイナリで確かめる。
対象経路: rotate-kek・checkpoint issue（資格つき 9 引数形）・rotate-credentials（旧・新）・rotate-signing-key・kura-server 起動。
引数: kura-server のパス、kura-cli のパス。ダミーの資格・鍵だけを使う。"""
import hashlib
import os
import re
import shutil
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
    """ディレクトリ直下の全項目（symlink・FIFO・ロックファイルを含む）の名前・権限・内容。"""
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        try:
            body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        except PermissionError:
            body = "unreadable"
        out[p.name] = (st.st_mode, body)
    return out


def start(state, key, reg, app, timeout=10):
    """サーバーを起動する。拒否なら (終了コード, 標準出力, 標準エラー)、待ち受けたら ('listening', ポート, プロセス)。"""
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


def cli_result(args, timeout=30):
    p = run_cli(args, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


with TemporaryDirectory() as folder:
    d = Path(folder)
    work = d / "w"
    work.mkdir()
    state, key, newkey = work / "state", work / "kek", work / "new.kek"
    reg, app, reg2, app2 = work / "reg", work / "app", work / "reg2", work / "app2"
    sk, newsk = work / "sign.key", work / "new.sign.key"
    secret_value = "DUMMY-k22b-secret-0001"
    key.write_bytes(os.urandom(32))
    newkey.write_bytes(os.urandom(32))
    sk.write_bytes(os.urandom(32))
    newsk.write_bytes(os.urandom(32))
    reg.write_bytes(b"dummy-k22b-reg-" + b"1" * 17)
    app.write_bytes(b"dummy-k22b-app-" + b"2" * 17)
    reg2.write_bytes(b"dummy-k22b-reg2" + b"3" * 17)
    app2.write_bytes(b"dummy-k22b-app2" + b"4" * 17)
    for p in (key, newkey, sk, newsk, reg, app, reg2, app2):
        p.chmod(0o600)
    assert run_cli(["init", state, key, 600]).stdout == b"ok\n"
    assert run_cli(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"

    needles = [secret_value.encode(), b"DUMMY-k22b"]
    needles += [x.read_bytes() for x in (key, newkey, sk, newsk, reg, app, reg2, app2)]
    needles += [hashlib.sha256(x.read_bytes()).hexdigest().encode() for x in (key, newkey, sk, newsk, reg, app, reg2, app2)]

    counter = [0]

    def fresh(prefix):
        counter[0] += 1
        return work / f"{prefix}.{counter[0]}"

    # 経路: 名前 → (役割 → (理由の語, 組み立て関数(差し替える資格のパス)))。差し替えない側は正しい資格のまま。
    def kek_route(role):
        return lambda p: ["rotate-kek", state, key, newkey] + ([p, app] if role == "reg" else [reg, p])

    def issue_route(role):
        return lambda p: ["checkpoint", "issue", state, key, sk, "gate", fresh("out.cp")] + ([p, app] if role == "reg" else [reg, p])

    def signing_route(role):
        return lambda p: ["rotate-signing-key", state, key, sk, newsk, fresh("out.pub")] + ([p, app] if role == "reg" else [reg, p])

    def creds_route(slot):
        def build(p):
            args = {"old_reg": reg, "new_reg": reg2, "old_app": app, "new_app": app2}
            args[slot] = p
            return ["rotate-credentials", state, key, args["old_reg"], args["new_reg"], args["old_app"], args["new_app"]]
        return build

    cli_routes = []  # (表示名, 組み立て, 役割別の従来の語)
    for role, word in (("reg", "bad_registration_file"), ("app", "bad_approval_file")):
        cli_routes.append((f"rotate-kek {role}", kek_route(role), word))
        cli_routes.append((f"checkpoint issue {role}", issue_route(role), word))
        cli_routes.append((f"rotate-signing-key {role}", signing_route(role), word))
    for slot, word in (
        ("old_reg", "bad_old_registration_file"),
        ("new_reg", "bad_new_registration_file"),
        ("old_app", "bad_old_approval_file"),
        ("new_app", "bad_new_approval_file"),
    ):
        cli_routes.append((f"rotate-credentials {slot}", creds_route(slot), word))

    def server_run(role):
        return lambda p: (state, key, p, app) if role == "reg" else (state, key, reg, p)

    srv_routes = []
    for role, word in (("reg", "bad_registration_file"), ("app", "bad_approval_file")):
        srv_routes.append((f"kura-server {role}", server_run(role), word))

    def check_all(path, expected, role_word=None, timeout=30):
        """全経路で期待した語（role_word が None でなければ経路ごとの役割別の従来の語）で拒否され、
        前後で作業ディレクトリ全体（ロックファイル・書き出し先を含む）が変わらず、値・ハッシュ・パスが出ない。"""
        for name, build, word in cli_routes:
            reason = word if expected is None else expected
            before = tree(work)
            code, out, err = cli_result(build(path), timeout=timeout)
            assert code == 1 and out == f"rejected\n{reason}\n".encode() and err == b"", (name, reason, code, out, err)
            assert all(n not in out and n not in err and str(path).encode() not in out + err for n in needles), name
            assert tree(work) == before, (name, reason)
        for name, build, word in srv_routes:
            reason = word if expected is None else expected
            before = tree(work)
            code, out, err = start(*build(path), timeout=timeout)
            assert code == 1 and out == f"rejected\n{reason}\n".encode() and err == b"", (name, reason, code, out, err)
            assert all(n not in out and n not in err and str(path).encode() not in out + err for n in needles), name
            assert tree(work) == before, (name, reason)   # 待ち受け前に終わり、状態像・ロックファイルも作らない

    bad = work / "cred.bad"

    def make(content, mode=0o600):
        if bad.is_symlink() or bad.exists():
            bad.unlink()
        bad.write_bytes(content)
        bad.chmod(mode)
        return bad

    # 1. 権限が 0600 でない資格（長さ・内容は正しい）: credential_file_mode
    for mode in (0o644, 0o640, 0o666, 0o400, 0o700, 0o620):
        make(reg.read_bytes(), mode)
        check_all(bad, "credential_file_mode")
    # 2. 長さが違う・空（権限は正しい）: 役割別の従来の語
    for n in (0, 1, 31, 33, 64):
        make(b"x" * n)
        check_all(bad, None)
    # 3. 権限と長さがともに違うときは権限の理由が優先される
    for n, mode in ((31, 0o644), (0, 0o666), (33, 0o400)):
        make(b"y" * n, mode)
        check_all(bad, "credential_file_mode")
    # 4. 存在しない: 役割別の従来の語
    bad.unlink()
    check_all(bad, None)
    # 5. symlink（実体は正しい資格・先が無い symlink）は symlink_refused。権限や長さが違っても symlink が優先される
    bad.symlink_to(reg)
    check_all(bad, "symlink_refused")
    bad.unlink()
    bad.symlink_to(work / "does-not-exist")
    check_all(bad, "symlink_refused")
    bad.unlink()
    short_target = work / "short.target"
    short_target.write_bytes(b"z" * 5)
    short_target.chmod(0o644)
    bad.symlink_to(short_target)
    check_all(bad, "symlink_refused")
    bad.unlink()
    short_target.unlink()
    # 6. ディレクトリ（権限 0600 でも 0755 でも）: 通常ファイルでないので役割別の従来の語（権限の理由より優先）
    for mode in (0o755, 0o700):
        bad.mkdir()
        bad.chmod(mode)
        check_all(bad, None)
        bad.rmdir()
    # 7. FIFO（open で待たない）: 役割別の従来の語
    os.mkfifo(bad)
    check_all(bad, None, timeout=10)
    bad.unlink()
    # 8. 既存のロックファイル（権限 0644）は、拒否では権限も内容も変えない
    lock = work / ".state.lock"
    lock.write_bytes(b"")
    lock.chmod(0o644)
    make(reg.read_bytes(), 0o644)
    check_all(bad, "credential_file_mode")
    assert stat.S_IMODE(lock.stat().st_mode) == 0o644
    lock.unlink()
    bad.unlink()

    # 9. 親ディレクトリを一覧できない資格は、検索権限があって読める配置・symlink・存在しない場合も含め input_dir_unreadable
    #    （root はディレクトリの権限を無視するため、非 root のときだけ確かめる）
    if os.geteuid() != 0:
        nolist = d / "nolist"
        nolist.mkdir()
        shutil.copy(reg, nolist / "ok600")        # 従来は読めた配置（資格は正しい 0600・32 バイト）
        (nolist / "ok600").chmod(0o600)
        shutil.copy(reg, nolist / "m644")
        (nolist / "m644").chmod(0o644)
        (nolist / "link").symlink_to(reg)
        (nolist / "short").write_bytes(b"s")
        (nolist / "short").chmod(0o600)
        nolist.chmod(0o300)
        try:
            for leaf in ("ok600", "m644", "link", "short", "absent"):
                check_all(nolist / leaf, "input_dir_unreadable")
        finally:
            nolist.chmod(0o700)

    # 10. 鍵と同値の資格: 常駐サーバーは same_key（役割別の語ではない）。人間側 CLI の既存の語は変えない
    for role in ("reg", "app"):
        keycopy = make(key.read_bytes())
        before = tree(work)
        code, out, err = start(*server_run(role)(keycopy))
        assert (code, out, err) == (1, b"rejected\nsame_key\n", b""), (role, code, out, err)
        assert tree(work) == before
    bad.unlink()
    # 登録資格と承認資格が同じパス・同じ値は従来どおり same_credentials
    copy = make(reg.read_bytes())
    for args in ((state, key, reg, reg), (state, key, reg, copy)):
        code, out, err = start(*args)
        assert (code, out, err) == (1, b"rejected\nsame_credentials\n", b""), (args, code, out, err)
    bad.unlink()

    # 11. 引数の別名（資格のパスが状態像・鍵と同じ）の語は変えない
    for role, word in (("reg", "bad_registration_file"), ("app", "bad_approval_file")):
        for alias in (key, state):
            before = tree(work)
            code, out, err = start(*server_run(role)(alias))
            assert (code, out, err) == (1, f"rejected\n{word}\n".encode(), b""), (role, alias, code, out, err)
            assert tree(work) == before
    # 経路をまたぐ優先順: 人間側 CLI の rotate-kek は旧鍵の失敗が資格より先（現状の検査順を保つ）
    badkey = work / "old.bad"
    badkey.write_bytes(b"k" * 7)
    badkey.chmod(0o600)
    link = work / "reg.link"
    link.symlink_to(reg)
    code, out, err = cli_result(["rotate-kek", state, badkey, newkey, link, app])
    assert (code, out, err) == (1, b"rejected\nbad_old_key_file\n", b""), (code, out, err)
    link.unlink()
    badkey.unlink()
    # rotate-credentials は資格を鍵より先に読む: 旧登録資格が symlink で鍵が長さ違いなら symlink_refused
    short_key = work / "short.kek"
    short_key.write_bytes(b"k" * 7)
    short_key.chmod(0o600)
    link.symlink_to(reg)
    code, out, err = cli_result(["rotate-credentials", state, short_key, link, reg2, app, app2])
    assert (code, out, err) == (1, b"rejected\nsymlink_refused\n", b""), (code, out, err)
    link.unlink()
    short_key.unlink()

    # 12. 拒否の後も、受け入れる資格の正常系は変わらない（通常ファイル・0600・32 バイト）
    result = start(state, key, reg, app)
    assert result[0] == "listening" and result[1] > 0, result
    stop(result[2])
    (work / ".state.lock").unlink(missing_ok=True)
    # 状態像に資格を拘束し（rotate-credentials 旧・新）、資格つきの checkpoint issue・rotate-signing-key・rotate-kek が通る
    assert run_cli(["rotate-credentials", state, key, reg, reg2, app, app2]).stdout == b"ok\n"
    assert run_cli(["rotate-credentials", state, key, reg2, reg, app2, app]).stdout == b"ok\n"
    cp = work / "ok.cp"
    proc = run_cli(["checkpoint", "issue", state, key, sk, "approval", cp, reg, app])
    assert proc.returncode == 0, proc.stdout
    assert cp.exists() and stat.S_IMODE(cp.stat().st_mode) == 0o600
    out_pub = work / "ok.pub"
    assert run_cli(["rotate-signing-key", state, key, sk, newsk, out_pub, reg, app]).stdout == b"ok\n"
    assert out_pub.exists()
    assert run_cli(["rotate-kek", state, key, newkey, reg, app]).stdout == b"ok\n"
    result = start(state, newkey, reg, app)
    assert result[0] == "listening" and result[1] > 0, result
    stop(result[2])

    # 13. エージェント向けクライアントには資格ファイルの入力経路を足していない。公開コマンドも変わらない
    for source in ("client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"credential_file_mode|load_credential_hash|registration_path|approval_path", text), source
    client = (repo / "kura" / "client.sigil").read_text(encoding="utf-8") + (repo / "kura" / "client_main.sigil").read_text(encoding="utf-8")
    assert sorted(set(re.findall(r'cmd == "([a-z-]+)"', client))) == ["audit", "call", "requests", "status"], client
print("K22b credential input ok")
