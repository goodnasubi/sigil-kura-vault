# Kura デモ手順書（K1 保管・K2 監査・K3 操作代行）

この手順で、Kura に秘密を預け、AI エージェントに秘密の中身を見せないまま操作を代行させ、
その記録を監査ログで確かめ、秘密を読み出す公開 API が無いことを確かめます。
使うのは、このリポジトリに今あるコード（`kura/`）と試験（`tests/`）、デモ用の
`docs/demo/kura_demo.sigil` だけです。

所要時間の目安は 5 分です。2026-12-13 にクラウドの Linux 環境で、この手順のとおり新しいディレクトリから
一周したとき、コマンドの実行時間の合計は約 2 分 10 秒でした（内訳は各節の見出し）。残りは出力を読む時間です。
いちばん長いのは Sigil 処理系のビルドです。

## 先に知っておくこと

- **値はすべてダミーです。** デモの鍵暗号鍵（KEK）は 1〜32 を並べた 32 バイト、預ける秘密は
  `DUMMY-KEY-not-a-real-secret-0000` です。本物の鍵や秘密は入れないでください。
  ダミーの値を書き換えるときは 32 バイト以上にしてください。今の `Vault.hmac` は、32 バイト未満の秘密では
  標準ライブラリの契約違反でプロセスが異常停止します（PR #16 で報告済みの未修正の問題）。
- **Kura はまだ使える製品ではありません。** デモは Sigil のプログラムから Kura の部品を直接呼びます。
  次のものはまだ無いので、手順にも出てきません。
  - エージェントから使う入口（API・CLI・サーバー）
  - 宛先への実際のネットワーク呼び出し（K3b-2）。デモの「操作の実行」は、保管した秘密を鍵にした
    HMAC-SHA256 で引数に署名し、認証子を返すところまでです。検閲に渡す「宛先からの応答」は、
    デモの中で手で作ったバイト列で代用します。
  - 承認の通知・画面（UI）、承認者の本人確認（rune-auth 連携）、承認簿・要求簿の永続。承認要求の経路の核（K4b）と承認イベントの監査ログ直接追記（K4c、`kura/approval_request.sigil`）は実装済みですが、このデモでは承認簿を直接使います。
  - 保管庫・監査ログのファイルへの保存。像（バイト列）を作って復元するところまでです。

## 0. セットアップ（約 2 分。実測はクローン 22 秒・ビルド 92 秒）

必要なもの: `git`、Rust のツールチェーン（`cargo`）、Linux。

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

## 1. 試験がすべて通ることを確かめる（約 10 秒）

```bash
bash tests/run.sh
```

K1・K2・K3a・K3b-1・K4a の検査と実行試験が順に流れ、最後に `K4a も全て通った` と出れば成功です。
途中で止まった場合は、その節の見出しが失敗した箇所です。

## 2. デモを一周する（数秒）

```bash
"$SIGIL" --root . --allow console --allow random docs/demo/kura_demo.sigil
echo "終了コード: $?"
```

Sigil は効果を既定ですべて拒否します。`--allow console` は表示のため、`--allow random` は
暗号化のデータ鍵・ノンスと承認のトークンを作るための許可です。最後に
`デモは最後まで期待どおりに動いた` と出て、終了コードが 0 なら成功です。
期待と違う結果があると、そこで止まり、検査の番号を表示して 0 以外で終わります。

出力は 5 つの段に分かれます。以下、段ごとに何を見ればよいかを書きます。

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
== 3. 承認つきの操作（K4a の核。承認の経路はまだ無いので、承認簿を直接使う）
人間 alice が、agent-1 の refund（この引数・期限 1000）を 1 回だけ承認した
承認を付けて refund を依頼（時刻 100）: 許可（認証子を受け取った）
同じ承認をもう一度使う: 拒否 NeedsApproval（有効な承認が無い）
```

`ApprovalBook.issue` で、行為者・操作・仕様の版・引数に結び付いた単回の承認を発行し、
`Gate.run_approved` に渡します。同じ承認の 2 回目は拒否されます（`kura/approval.sigil`）。
時刻はデモが渡す整数で、時計は読みません。承認者に通知して画面で承認してもらう経路はまだありません。

### 2-4. 応答の検閲（K3b-1）

```text
== 4. 応答の検閲（K3b-1。宛先からの応答は手で作った値で代用）
検閲後にエージェントへ返す応答: {"status":"ok","echo":"[REDACTED]"}
```

宛先が秘密をそのまま応答に含めて返した場合を想定し、`Vault.censor` が保管中の秘密と一致する部分を
`[REDACTED]` に置き換えます。実際のネットワーク呼び出しは未実装なので、応答はデモの中で作った値です。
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
```

書き込み（`put`）と、使用した結果だけを返すもの（`hmac` は認証子、`censor` は検閲後のバイト列）、
暗号化済みの像（`to_bytes`・`from_bytes`）、有無と数（`contains`・`count`）だけで、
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
なお、ここで確かめているのは公開 API の面です。

## 片付け

```bash
cd ../.. && rm -rf kura-demo
```

## 関連

- 設計判断: [ADR 0001 脅威モデル・信頼境界・初期範囲](../decisions/0001-kura-threat-model-and-scope.md)
- 実装: `kura/vault.sigil`（K1・K3b-1）、`kura/audit.sigil`（K2）、`kura/gate.sigil`（K3a）、`kura/approval.sigil`（K4a）
- 試験: `tests/run.sh` と `tests/*.sigil`
