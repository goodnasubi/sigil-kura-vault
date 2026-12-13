# Kura デモ手順書（K1〜K8a の現状に対応）

この手順で、Kura に秘密を預け、AI エージェントに秘密の中身を見せないまま操作を代行させ、
その記録を監査ログで確かめ、秘密を読み出す公開 API が無いことを確かめます。
手順は 2 つに分かれます。

- **A. 部品デモ（2・3 節）**: Sigil のプログラム `docs/demo/kura_demo.sigil` が Kura の部品（保管庫・操作ゲート・承認簿・監査ログ）を直接呼び、仕組みの核を一周します。
- **B. 実物の一周（4 節）**: 実際にビルドした常駐サーバー（K7）とエージェント向けクライアント（K8a）を、ダミー秘密とローカルの受け口だけで動かします。人間用の資格つき登録 → クライアントで操作依頼 → 承認要求の要約確認 → 資格つき決定 → 単回実行 → 監査確認、そして資格なしの登録・決定が拒否されること、クライアントに登録・決定・秘密読み出しの経路が無いことを、その場で確かめます。

使うのは、このリポジトリに今あるコード（`kura/`）と試験（`tests/`）、`docs/demo/kura_demo.sigil` だけです。
追加で `python3`（ローカルの受け口用）と `curl` が要ります。

所要時間の目安は 10 分です。部品デモ（2026-12-13 にクラウドの Linux 環境で新しいディレクトリから実行）は、
コマンドの実行時間の合計が約 2 分 10 秒でした（内訳は各節の見出し）。実物の一周のビルドと実行は 1 分ほどです。
残りは出力を読む時間です。いちばん長いのは Sigil 処理系のビルドです。

## 先に知っておくこと

- **値はすべてダミーです。** デモの鍵暗号鍵（KEK）は 1〜32 を並べた 32 バイト、預ける秘密は
  `DUMMY-KEY-not-a-real-secret-0000` です。本物の鍵や秘密は入れないでください。
  ダミーの値を書き換えるときは 32 バイト以上にしてください。今の `Vault.hmac` は、32 バイト未満の秘密では
  標準ライブラリの契約違反でプロセスが異常停止します（PR #16 で報告済みの未修正の問題）。
- **Kura はまだ使える製品ではありません。** 現在の到達点は次のとおりです（K8a まで実装済み）。
  - 保管（K1）・監査ログ（K2）・操作ゲートと応答の検閲（K3）・承認フロー（K4）・ファイル保存（K5）
  - ローカル CLI（K6b）と、127.0.0.1 限定の常駐サーバー（K7a）。許可・却下（K7b）と、秘密・操作仕様の登録（K7c）にはそれぞれ別の資格が必要です（K9b）。資格なし・誤資格の試みは監査に残ります（K9a）。
  - エージェント向けクライアント（K8a）。操作依頼・承認要求の要約確認・監査確認の 4 コマンドだけで、ファイルを開かず、127.0.0.1 以外へは接続しません。
  - 宛先への実際の呼び出し（K3b-2）。保管した秘密を Bearer 認証ヘッダに使う HTTP/1.1 呼び出しです。この手順ではローカルの受け口（`python3` の小さなサーバー）だけに送ります。

  次のものはまだ無いので、手順にも出てきません。
  - 外部公開・ネットワーク待ち受けの公開（0.0.0.0 等）・TLS 終端
  - 承認の通知・画面（UI）、承認者・登録者の本人確認（rune-auth 連携）。資格が示すのは人間側の経路を通ったことだけで、個人の確認ではありません。
  - 実在サービスへの本番呼び出しとその運用

  なお、2・3 節の部品デモは Kura の部品を直接呼ぶ版です。操作の実行は、保管した秘密を鍵にした HMAC-SHA256 で引数に署名し、認証子を返すところまでで、「宛先からの応答」は手で作ったバイト列で代用します。実際の呼び出しは 4 節で確かめます。

## 0. セットアップ（約 2 分。実測はクローン 22 秒・ビルド 92 秒）

必要なもの: `git`、Rust のツールチェーン（`cargo`）、`python3`、`curl`、Linux。

CI（`.github/workflows/ci.yml`）と同じコミットの Sigil 処理系を作ります。

```bash
mkdir kura-demo && cd kura-demo
git clone https://github.com/goodnasubi/sigil-kura-vault kura

# CI が固定している Sigil のコミット（ci.yml の SIGIL_COMMIT と同じ値）
git init -q sigil && cd sigil
git remote add origin https://github.com/goodnasubi/sigil
git fetch --depth 1 origin 1815eb641f47b3ff53686b5d9b072cee8e20d88b
git checkout -q FETCH_HEAD
cargo build --release --locked --bin sigil
export SIGIL="$PWD/target/release/sigil"

cd ../kura
```

以降はすべて `kura`（このリポジトリの根）で実行します。`ci.yml` の `SIGIL_COMMIT` が更新されていたら、
上の `git fetch` のコミットもその値に合わせてください。

## 1. 試験がすべて通ることを確かめる

```bash
bash tests/run.sh
```

K1〜K8a の検査と実行試験、実バイナリでの一周が順に流れ、最後に `K8b デモも通った` と出れば成功です（部品デモの検査・実行もここに含まれます）。
途中で止まった場合は、直前に表示された節の見出しが失敗した箇所です。
（root で実行すると、読めないファイルを作っても読めてしまうため、K6b の試験の 1 件が失敗します。非 root のアカウントで実行してください。CI は非 root です。）

## 2. 部品デモを一周する（数秒）

```bash
"$SIGIL" --root . --allow console --allow random docs/demo/kura_demo.sigil
echo "終了コード: $?"
```

Sigil は効果を既定ですべて拒否します。`--allow console` は表示のため、`--allow random` は
暗号化のデータ鍵・ノンスと承認のトークンを作るための許可です。最後に
`デモは最後まで期待どおりに動いた` と出て、終了コードが 0 なら成功です。
期待と違う結果があると、そこで止まり、検査の番号を表示して 0 以外で終わります。

出力は 5 つの段に分かれます（以降の抜粋は、この手順の出力と一致します）。以下、段ごとに何を見ればよいかを書きます。

### 2-1. 秘密を預ける（K1）

```text
== 1. 秘密を預ける（K1）
預けた名前: demo/api-key
版: 1
保管している数: 1
保存像（to_bytes）に平文が入っているか: いいえ
```

`Vault.put` で、ダミーの API キーを `demo/api-key` という名前で預けます。保管庫は秘密ごとの
データ鍵（DEK）で AES-256-GCM 暗号化し、DEK を KEK で包みます（`kura/vault.sigil`）。
保存用の像（`Vault.to_bytes`）を作り、その中にダミーの値がそのまま現れないことを確かめています。

### 2-2. AI に中身を見せずに操作を代行させる（K3a）

```text
== 2. AI に中身を見せずに操作を代行させる（K3a）
人間が仕様を登録: charge（承認不要・上限 2 回）、refund（承認が要る）
agent-1 が charge を依頼: 許可（認証子を受け取った）
エージェントが受け取ったもの（HMAC-SHA256 の認証子）: 840833b900503827b6880da21f335d44cb83a15c92eff6ea3ea6330f4fdc2d2e
その中に秘密の値が入っているか: いいえ
宛先を evil.example.test に差し替えて依頼: 拒否 Destination（宛先が仕様と違う）
仕様に無い操作 export-key を依頼: 拒否 UnknownOp（仕様に無い操作）
承認なしで refund を依頼: 拒否 NeedsApproval（有効な承認が無い）
charge を 2 回目: 許可（認証子を受け取った）
charge を 3 回目: 拒否 OverLimit（回数の上限を超えた）
```

人間が `op_spec` で操作の仕様（宛先のホスト・メソッド・パス、使う秘密の名前、回数の上限、承認の要否）を
`Gate.add_op` で登録します。エージェント役の `agent-1` は `request` で「操作名・宛先・引数」だけを送り、
`Gate.run` が判定します。エージェントは秘密の名前も値も送らず、受け取るのは 32 バイトの認証子だけです。
宛先の差し替え・仕様に無い操作・承認の要る操作・上限超過は、どれも実行されずに拒否されます
（`kura/gate.sigil`）。

認証子の値は、ダミーの鍵と引数が固定なので毎回同じになります。

### 2-3. 承認つきの操作（K4a の核）

```text
== 3. 承認つきの操作（K4a の核。この部品デモでは承認の経路を通さず、承認簿を直接使う）
人間 alice が、agent-1 の refund（この引数・期限 1000）を 1 回だけ承認した
承認を付けて refund を依頼（時刻 100）: 許可（認証子を受け取った）
同じ承認をもう一度使う: 拒否 NeedsApproval（有効な承認が無い）
```

`ApprovalBook.issue` で、行為者・操作・仕様の版・引数に結び付いた単回の承認を発行し、
`Gate.run_approved` に渡します。同じ承認の 2 回目は拒否されます（`kura/approval.sigil`）。
時刻はデモが渡す整数で、時計は読みません。承認要求の登録と資格つきの決定は、4 節で実物を使って確かめます（承認者への通知・画面は後段です）。

### 2-4. 応答の検閲（K3b-1）

```text
== 4. 応答の検閲（K3b-1。宛先からの応答は手で作った値で代用）
検閲後にエージェントへ返す応答: {"status":"ok","echo":"[REDACTED]"}
```

宛先が秘密をそのまま応答に含めて返した場合を想定し、`Vault.censor` が保管中の秘密と一致する部分を
`[REDACTED]` に置き換えます。この部品デモは実際のネットワーク呼び出しをしないので、応答はデモの中で作った値です（実際の呼び出しは 4 節）。
符号化・分割などで形を変えられた秘密は伏せられません（`kura/vault.sigil` の `censor` の注記）。

### 2-5. 監査記録を確認する（K2）

```text
== 5. 監査記録を確認する（K2）
記録の数（拒否も含む）: 8
0 番目の操作: charge
1 番目の操作: charge
2 番目の操作: export-key
3 番目の操作: refund
4 番目の操作: charge
5 番目の操作: charge
6 番目の操作: refund
7 番目の操作: refund
監査の像に秘密の値が入っているか: いいえ
監査の像に引数の値そのものが入っているか: いいえ
像から復元した記録のハッシュ連鎖は無傷か: はい
末尾のハッシュ（切り詰めの検出に使う）: 2c4d37a50c8bbfd14bb4b25e5f27b30da55e03ba25f0aeac0dc384def8eabd02
記録を 1 バイト書き換えた像を復元すると拒否されるか: はい
```

操作ゲートは、許可の前と拒否のたびに監査ログへ追記します（2-2 と 2-3 の 8 回の依頼が 8 件）。
記録に残るのは行為者・操作名・仕様の版・承認者と、引数の SHA-256 だけです。
監査の像（`Gate.audit_bytes`）に秘密も引数の値も入っていないこと、`AuditLog.from_bytes` で復元すると
ハッシュ連鎖が無傷であること、1 バイト書き換えると復元が拒否されることを確かめています
（`kura/audit.sigil`）。末尾の記録が丸ごと消された場合は連鎖だけでは分からないので、
呼び出し側が末尾のハッシュを持っておき `AuditLog.matches_head` で照合します。

## 3. 秘密を読み出す公開 API が無いことを確かめる（約 1 分）

保管庫の公開メソッドを、処理系の仕様表示で一覧にします。

```bash
"$SIGIL" spec --root . kura/vault.sigil | grep '^メソッド.*（公開）'
```

```text
メソッド Vault.new（公開）
メソッド Vault.put（公開）
メソッド Vault.to_bytes（公開）
メソッド Vault.from_bytes（公開）
メソッド Vault.contains（公開）
メソッド Vault.count（公開）
メソッド Vault.hmac（公開）
メソッド Vault.censor（公開）
メソッド Vault.http_call（公開）
メソッド Vault.save_file（公開）
メソッド Vault.load_file（公開）
```

書き込み（`put`）と、使用した結果だけを返すもの（`hmac` は認証子、`censor` は検閲後のバイト列、`http_call` は検閲後の応答）、
暗号化済みの像（`to_bytes`・`from_bytes`・`save_file`・`load_file`）、有無と数（`contains`・`count`）だけで、
秘密の値を返すメソッドはありません。各メソッドの戻り値の型は、`grep` を外して全文を表示すると確かめられます。

次に、読み出そうとするプログラムを書いて、検査で拒否されることを見ます（試したら消します）。

```bash
cat > read_try.sigil <<'EOF'
module read_try
  targets server
  trust none

use kura.vault.Vault;

pub fn main() -> Int
  intent "保管した秘密を読み出そうとする（検査で拒否されるはず）"
  requires none
  ensures none
  effects none
{
  match Vault.new(Secret.from_bytes(Bytes.new())) {
    Ok(v) => {
      let r = v.get(&"demo/api-key");
    }
    Err(e) => {}
  }
  return 0;
}
EOF
"$SIGIL" check --root . read_try.sigil
rm read_try.sigil
```

次のように出て、検査が失敗します（終了コード 1）。

```text
read_try.sigil:15:7: 型エラー: 型 `Vault` にメソッド `get` がない
```

この公開メソッドの集合は `tests/run.sh` の 2 節で固定されています。公開メソッドが増えたり、
公開の戻り値に `Secret` を含むものが現れたりすると、試験（と CI）が失敗します。
なお、ここで確かめているのは公開 API の面です。サーバー・クライアントの面は 4 節で確かめます。

## 4. 実物の一周: 常駐サーバーとエージェント向けクライアント（約 2 分）

K7（常駐サーバー）と K8a（クライアント）を実際にビルドして動かします。登場人物は 3 つです。

- **人間（あなた）**: このデモでは両役を担当し、登録者は `registration.bin`、承認者は `approval.bin` を使います。
- **サーバー**: 状態を保持して待ち受けます（127.0.0.1 限定）。
- **エージェント**: `kura-client` とポート番号だけを持ちます。状態ファイル・鍵・資格は持ちません。

宛先には、手元の `python3` で立てるダミーの受け口（127.0.0.1:18080）を使います。実在のサービスは呼びません。
手順は上の「0. セットアップ」のあと、`kura` ディレクトリで実行します。`SIGIL` は 0 節で設定したものです。
ポート 18080 が使用中なら、受け口のポートと 4-3 の宛先を同じ別の番号に変えてください。

### 4-1. 実行ファイルを作り、作業ディレクトリを用意する

```bash
mkdir -p ../work && for t in main:kura-cli server_main:kura-server client_main:kura-client; do
  "$SIGIL" build --raw-argv "kura/${t%%:*}.sigil" main -o "../work/${t##*:}"
done
cd ../work

# 受け口（ダミー。何を受け取っても固定の応答を返す。HTTP/1.1 で返すこと）
cat > receiver.py <<'EOF'
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = b'{"status":"ok","note":"dummy receiver"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
EOF
python3 receiver.py 18080 &
RCV=$!

# 鍵（ダミー）と、互いにも鍵にも依存しない登録資格・承認資格を新しいファイルに一度だけ作る
head -c 32 /dev/urandom > kek.bin && chmod 600 kek.bin
(umask 077; set -C; head -c 32 /dev/urandom > registration.bin)
(umask 077; set -C; head -c 32 /dev/urandom > approval.bin)
./kura-cli init state.bin kek.bin 600     # 状態像を新規作成。承認の有効秒数は 600
```

`init` は `ok` と出して終了コード 0 で終わります。鍵と資格は乱数のダミーで、文書にも記録にも値は出ません。
本番の鍵・資格の入手と運用は、この手順の範囲外です。

### 4-2. サーバーを起動する

```bash
./kura-server state.bin kek.bin registration.bin approval.bin 127.0.0.1 0 > srv.out 2> srv.err &
SRV=$!
until [ "$(wc -l < srv.out)" -ge 2 ]; do sleep 0.1; done
cat srv.out
PORT="$(sed -n 2p srv.out)"
```

```text
listening
37219
```

2 行目は空きポート番号です（実行ごとに変わります）。以降は `$PORT` を使います。

### 4-3. 人間が資格つきで秘密と操作仕様を登録する（拒否も確かめる）

まず資格なしで登録を試みます。登録は拒否され、監査ログに試みが 1 件残ります。

```bash
printf 'api/demo\nDUMMY-demo-secret-0001\n' |
  curl -sS --noproxy '*' -w '\nHTTP %{http_code}\n' --data-binary @- "http://127.0.0.1:$PORT/v1/secrets"
```

```text
rejected
approval_required

HTTP 403
```

登録資格つきで、ダミー秘密と、承認が必要な操作 `pay`（宛先は受け口、上限 3 回）を登録します。
資格の生バイト列は本文の先頭に付けるので、コマンド引数にも画面にも残りません。

```bash
{ cat registration.bin; printf '\napi/demo\nDUMMY-demo-secret-0001\n'; } |
  curl -sS --noproxy '*' -w '\nHTTP %{http_code}\n' --data-binary @- "http://127.0.0.1:$PORT/v1/secrets"
{ cat registration.bin; printf '\npay\n1\n127.0.0.1:18080\nPOST\n/v1/pay\napi/demo\n3\nyes\n'; } |
  curl -sS --noproxy '*' -w '\nHTTP %{http_code}\n' --data-binary @- "http://127.0.0.1:$PORT/v1/ops"
```

どちらも次のように出ます。

```text
ok

HTTP 200
```

### 4-4. エージェントがクライアントで操作を依頼し、承認要求を確かめる

ここからはエージェントの役です。使うのは `kura-client` とポート番号だけです。依頼の引数（`amount=100`）は標準入力で渡し、コマンド引数に残しません。

```bash
printf 'amount=100\n' | ./kura-client "$PORT" call agent-1 pay 127.0.0.1:18080 POST /v1/pay; echo "終了コード: $?"
```

```text
ok
pending
1
終了コード: 0
```

`pay` は承認が要る操作なので、実行されずに承認要求 1 番が登録されました（`pending` は成功として扱い、終了コード 0 です）。要約を確かめます。

```bash
./kura-client "$PORT" requests
```

```text
ok
1
1
agent-1
pay
1
pending

1797167001
```

```bash
./kura-client "$PORT" status 1
```

```text
ok
1
agent-1
pay
1
pending

1797167001
```

`status` の出力は、先頭の `ok`、要求番号、行為者、操作名、仕様の版、状態（`pending`）、承認者（未決定なので空行）、期限（実行ごとに変わる値）です。`requests` は同じ並びの要求を、先頭の `ok` の次に件数（ここでは 1）をつけて一覧にします。どちらにも、依頼の引数の値や秘密は含まれません。

### 4-5. 資格なしの決定が拒否され、クライアントに決定の経路が無いことを確かめる

```bash
# 資格なしで許可しようとする（サーバーが拒否する）
printf 'allow\nalice\n' |
  curl -sS --noproxy '*' -w '\nHTTP %{http_code}\n' --data-binary @- "http://127.0.0.1:$PORT/v1/requests/1/decide"

# クライアントから決定・登録・秘密読み出しを試みる（コマンド自体が無い。使い方の誤り）
./kura-client "$PORT" decide 1 allow alice </dev/null; echo "終了コード: $?"
./kura-client "$PORT" put api/demo </dev/null; echo "終了コード: $?"
./kura-client "$PORT" get api/demo </dev/null; echo "終了コード: $?"

# 秘密を読み出す経路が無い（GET /v1/secrets は 405）
curl -sS --noproxy '*' -o /dev/null -w 'HTTP %{http_code}\n' "http://127.0.0.1:$PORT/v1/secrets"

# 拒否された試み（4-3 の資格なし登録と、上の資格なし決定）は承認の監査ログに記録されている
./kura-client "$PORT" audit
```

```text
rejected
approval_required

HTTP 403
usage
終了コード: 2
usage
終了コード: 2
usage
終了コード: 2
HTTP 405
ok
1
intact
3
intact
```

`audit` の 4 行目が承認の監査ログの件数です。資格なし・誤資格の登録／決定の試みは、拒否（403）されたうえで、経路の種別（`put_secret`・`register_op`・`decide`）と「拒否」だけが 1 件ずつここへ記録されます（K9a）。提示された資格・秘密・依頼本文は記録されません。続けて試みても記録は 64 件で止まり、以降は `suppressed` の 1 件だけが残ります（上限の詳しい扱いは [README](../../README.md) を参照）。

### 4-6. 人間が要約を確認して資格つきで許可し、エージェントが単回実行する

人間が `status` の要約（行為者・操作・版）を確かめたうえで、承認資格つきで許可します。承認者名は監査用の記録で、行為者と同名の決定は拒否されます。

```bash
{ cat approval.bin; printf '\nallow\nalice\n'; } |
  curl -sS --noproxy '*' -w '\nHTTP %{http_code}\n' --data-binary @- "http://127.0.0.1:$PORT/v1/requests/1/decide"
```

```text
ok
1
agent-1
pay
1
approved
alice
1797167001

HTTP 200
```

エージェントが同じ依頼をもう一度出すと、承認が 1 回だけ使われて、サーバーが保管した秘密を Bearer 認証ヘッダにつけて宛先（受け口）を呼びます。エージェントに返るのは検閲を通した応答だけです。

```bash
printf 'amount=100\n' | ./kura-client "$PORT" call agent-1 pay 127.0.0.1:18080 POST /v1/pay; echo "終了コード: $?"
```

```text
ok
done
200
{"status":"ok","note":"dummy receiver"}
終了コード: 0
```

承認は単回です。同じ依頼をもう一度出すと、実行されずに新しい承認要求（2 番）になります。

```bash
printf 'amount=100\n' | ./kura-client "$PORT" call agent-1 pay 127.0.0.1:18080 POST /v1/pay; echo "終了コード: $?"
```

```text
ok
pending
2
終了コード: 0
```

### 4-7. 監査を確認し、秘密が漏れていないことを確かめて片付ける

```bash
./kura-client "$PORT" audit
```

```text
ok
4
intact
5
intact
```

4 行は順に、操作ゲートの監査の件数・完全性、承認要求の監査の件数・完全性です。承認側の 5 件は、承認要求の登録 2 件と許可 1 件、4-3・4-5 で拒否された資格なしの試み 2 件の合計です（4-5 の時点の 3 件は、登録 1 件と試み 2 件）。`intact` はハッシュ連鎖が無傷という意味で、壊れていれば `broken` を含む本文で終了コード 1 になります。

ダミー秘密が状態ファイル・サーバーの出力のどこにも平文で現れないことを確かめ、サーバーと受け口を止めます。

```bash
grep -l 'DUMMY-demo-secret-0001' state.bin srv.out srv.err && echo "漏れている" || echo "状態・出力に秘密なし"
kill "$SRV" "$RCV"; wait 2>/dev/null
```

```text
状態・出力に秘密なし
```

サーバーを止めたあとに `./kura-client "$PORT" audit` を実行すると、接続できず `rejected` / `connect_failed`（終了コード 1）になります。成功を装うことはありません。

### 4-8. 手順の中で知っておくこと

- ここまでの出力は、実際にビルドしたバイナリで 2026-12-13 にクラウドの Linux 環境で実行した結果です。ポート番号と、期限の値（`1797167001`）は実行ごとに変わります。
- 宛先の受け口が HTTP/1.0 で応答すると、Kura は応答を受け付けず、`call` が `rejected` / `connect_failed` を返します（受け口は HTTP/1.1 で応答してください。4-1 の受け口はそうしています）。理由の語が実態と合わない点は、この手順では直さず、PR 本文で報告しています。
- 両資格はそれぞれ 0600・32 バイトで、鍵と異なる値が必要です。同一ファイルや同一値の指定は待ち受け前に `same_credentials` で拒否されます。役割の取り違えも誤資格です。資格なし・誤資格の試みは拒否され、承認の監査ログへ経路の種別だけが記録されます（4-5。K9a）。
- 検証に使った値はすべてダミーです。秘密の実値・資格の値・鍵の値は、この文書にも記録にも含まれていません。

## 片付け

```bash
cd ../.. && rm -rf kura-demo
```

4 節の途中でやめた場合は、先に `kill "$SRV" "$RCV"` でサーバーと受け口を止めてください。

## 関連

- 設計判断: [ADR 0001 脅威モデル・信頼境界・初期範囲](../decisions/0001-kura-threat-model-and-scope.md)
- 実装: `kura/vault.sigil`（K1・K3b）、`kura/audit.sigil`（K2）、`kura/gate.sigil`（K3a）、`kura/approval.sigil`（K4a）、`kura/server.sigil`・`kura/server_main.sigil`（K7）、`kura/client.sigil`・`kura/client_main.sigil`（K8a）
- 試験: `tests/run.sh` と `tests/*.sigil`
