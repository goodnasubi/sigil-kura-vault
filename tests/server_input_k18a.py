"""K18a: 常駐サーバー（kura-server）の起動時ファイル入力の閉じ方（鍵 0600・非通常ファイル・symlink 拒否、
状態像の symlink 拒否、親ディレクトリを一覧できない入力を通さない）を実バイナリで確かめる。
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


def run_cli(args, stdin=b""):
    return subprocess.run([cli, *map(str, args)], input=stdin, capture_output=True, timeout=30)


def tree(folder):
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        out[p.name] = (st.st_mode, body)
    return out


def start(state, key, reg, app, timeout=10):
    """サーバーを起動する。拒否なら (終了コード, 標準出力, 標準エラー)、待ち受けたら ('listening', ポート, プロセス)。
    起動出力の読み取りにも期限を設ける（FIFO の open で待ち続けるなどの退行を、ハングではなく失敗として報告する）。"""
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


def reject(result, reason, needles):
    code, out, err = result
    assert code == 1 and out == f"rejected\n{reason}\n".encode() and err == b"", result   # 待ち受け前に、理由の語だけで終了する
    assert all(n not in out and n not in err for n in needles), result


with TemporaryDirectory() as folder:
    d = Path(folder)
    work = d / "w"
    work.mkdir()
    state, key = work / "state", work / "kek"
    reg, app = work / "reg", work / "app"
    key.write_bytes(os.urandom(32))
    reg.write_bytes(b"dummy-k18a-reg-" + b"1" * 17)
    app.write_bytes(b"dummy-k18a-app-" + b"2" * 17)
    for p in (key, reg, app):
        p.chmod(0o600)
    assert run_cli(["init", state, key, 600]).stdout == b"ok\n"
    secret_value = "DUMMY-k18a-secret-0001"
    assert run_cli(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"
    audit_before = run_cli(["audit", state, key]).stdout

    needles = [secret_value.encode(), key.read_bytes(), reg.read_bytes(), app.read_bytes(), b"DUMMY-k18a"]
    needles += [hashlib.sha256(x.read_bytes()).hexdigest().encode() for x in (key, reg, app)]

    # 0600 の鍵・通常ファイルでは従来どおり 127.0.0.1 で待ち受けて起動できる
    result = start(state, key, reg, app)
    assert result[0] == "listening" and result[1] > 0, result
    stop(result[2])
    state_bytes = state.read_bytes()
    base = {n for n in os.listdir(work)}
    for n in (".state.lock",):
        (work / n).unlink(missing_ok=True)
    before = tree(work)

    # 0600 以外の鍵は key_file_mode で拒否される（待ち受け前、副作用なし）
    for mode in (0o644, 0o640, 0o666, 0o400, 0o700, 0o620):
        bad = work / "bad.kek"
        bad.write_bytes(key.read_bytes())          # 内容は正しい鍵。権限だけが違う
        bad.chmod(mode)
        reject(start(state, bad, reg, app), "key_file_mode", needles)
        bad.unlink()
        assert tree(work) == before, oct(mode)     # 状態像・ロックファイルを含め、何も変わらない
    # 権限が正しくても、長さが違う・無い鍵は従来の bad_key_file のまま
    short = work / "short.kek"
    short.write_bytes(b"x" * 10)
    short.chmod(0o600)
    reject(start(state, short, reg, app), "bad_key_file", needles)
    short.unlink()
    reject(start(state, work / "nokey", reg, app), "bad_key_file", needles)

    # symlink の鍵・状態像（宙ぶらりんを含む）は symlink_refused
    klink = work / "kek.link"
    klink.symlink_to(key)
    slink = work / "state.link"
    slink.symlink_to(state)
    dangling = work / "dangling.link"
    dangling.symlink_to(work / "does-not-exist")
    reject(start(state, klink, reg, app), "symlink_refused", needles)
    reject(start(state, dangling, reg, app), "symlink_refused", needles)
    reject(start(slink, key, reg, app), "symlink_refused", needles)
    reject(start(dangling, key, reg, app), "symlink_refused", needles)
    for p in (klink, slink, dangling):
        p.unlink()

    # 通常ファイルでない鍵（ディレクトリ・FIFO）は bad_key_file。FIFO で待たされない
    kdir = work / "kek.dir"
    kdir.mkdir()
    reject(start(state, kdir, reg, app), "bad_key_file", needles)
    kdir.rmdir()
    fifo = work / "kek.fifo"
    os.mkfifo(fifo)
    reject(start(state, fifo, reg, app), "bad_key_file", needles)
    fifo.unlink()

    # 親ディレクトリに検索権限（x）はあるが一覧の権限（r）が無く、種類を確かめられない入力は通さない
    # （root はディレクトリの権限を無視するため、非 root のときだけ確かめる）
    if os.geteuid() != 0:
        nolist = d / "nolist"
        nolist.mkdir()
        (nolist / "k644").write_bytes(key.read_bytes())
        (nolist / "k644").chmod(0o644)
        (nolist / "k600").write_bytes(key.read_bytes())
        (nolist / "k600").chmod(0o600)
        (nolist / "klink").symlink_to(key)
        (nolist / "state").write_bytes(state.read_bytes())
        (nolist / "state.link").symlink_to(state)
        nolist.chmod(0o300)
        try:
            for name in ("k644", "k600", "klink"):
                reject(start(state, nolist / name, reg, app), "input_dir_unreadable", needles)
            for name in ("state", "state.link"):
                reject(start(nolist / name, key, reg, app), "input_dir_unreadable", needles)
            assert tree(work) == before
        finally:
            nolist.chmod(0o700)

    # 拒否のあとも状態像・監査記録は変わらず、正常系は従来どおり起動できる
    assert state.read_bytes() == state_bytes
    assert run_cli(["audit", state, key]).stdout == audit_before
    result = start(state, key, reg, app)
    assert result[0] == "listening", result
    stop(result[2])

    # エージェント向けクライアントには新しい経路が無く、公開コマンドは変わっていない
    new_words = r"symlink_refused|key_file_mode|input_dir_unreadable|guard_key_file|guard_state_input|find_entry_kind"
    for source in ("client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(new_words, text), source
    client = (repo / "kura" / "client.sigil").read_text(encoding="utf-8")
    assert sorted(re.findall(r'^  if cmd == "([a-z]*)" \{$', client, re.M)) == ["audit", "call", "requests", "status"]
    # 待ち受けは 127.0.0.1 のまま（0.0.0.0 は従来どおり拒否）
    proc = subprocess.run([server, state, key, reg, app, "0.0.0.0", "0"], capture_output=True, timeout=10)
    assert proc.returncode == 1 and proc.stdout == b"rejected\nhost_not_loopback\n", proc
print("K18a server file input ok")
