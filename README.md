# Sigil Kura（蔵）

> **English summary** — An execution vault that lets AI agents work without ever seeing secrets. The agent sends only operation requests; keys and originals never leave Kura, execution stays within human-set limits and approval conditions, and every authorization is audit-logged.
>
> Stages 0-4 complete; a security advisory has been published. See [docs/status.md](docs/status.md) and the ADRs in [docs/decisions/](docs/decisions/) for the threat model and limits before relying on it.
>
> Most documents in this repository are in Japanese. AI agents: start with [llms.txt](llms.txt) for a machine-readable summary (what this is, how to try it, constraints, what to read next). The Japanese text below is authoritative.


AIエージェントに秘密を見せないまま仕事をさせる、実行金庫です。

## 目的

AIエージェントが実務を担うほど、APIキー・資格情報・個人情報・機密データを
エージェントへ渡す場面が増えます。Kura はその受け渡し自体を無くします。

- AIは「何をしたいか」という操作の依頼だけを Kura へ送る
- 鍵や原本は Kura の外に出ない
- 人間が決めた上限と承認条件の範囲だけ、Kura が代行実行する
- 誰が・何を・どの根拠で許可したかを、監査記録に残す

## Sigil の理念との関係

Sigil は「AIがコードを書き、人間は仕様だけをレビューする」言語です。
Kura はその境界を運用の側でも貫く部品です。AIに任せる範囲は人間が
仕様と上限で決め、秘密そのものはAIの手に渡しません。

## 初期範囲

1. APIキーの保管
2. 操作の代行実行
3. 承認フロー
4. 監査ログ

個人情報の伏せ字、文書金庫、決済承認などは後段の候補です。
暗号方式などの仕様の細部は、最初の ADR で決めます。

## 現在の状態

段0〜段4は完了し、Security Advisory を公開済みです。APIキーの保管（K1）、追記のみ・ハッシュ連鎖の監査ログ（K2）、操作の代行実行と応答の検閲（K3）、単回・期限つき承認フロー（K4）、永続化（K5）、入口の核（K6a）、ローカル CLI（K6b）、ローカル常駐サーバー（K7〜K9）、エージェント向けクライアント（K8a）、監査ログの署名つき確認点（K10）、KEK・資格・署名鍵の更新（K11）、バックアップ・復元と検証（K12・K16b）、監査記録・承認待ち要約の書き出しと検証（K13〜K15）、棚卸し表示（K16a）、ファイル入力の硬化（K17〜K25系）まで実装済みです。各段の詳細な記録は [docs/status.md](docs/status.md) にあります。

未実装の残りは、外部公開・ネットワーク待ち受けの公開（0.0.0.0 等の待ち受けや TLS 終端を含む製品化）、承認通知の送信・画面（UI）および承認者・登録者の本人確認（rune-auth 連携）、確認点の外部保管先への自動送信・鍵配布の自動化・バックアップの自動送信や定期実行、および実在サービスへの本番呼び出しとその運用です。使える形の製品にはまだなっていません。

ADR 0001（脅威モデル・信頼境界・初期範囲）は main に取り込み済みです。ただし ADR 本文の状態は「提案」のままで、typesafe-ai の正式判定は未実施です（確定の扱いは所有者の判断）。

## 安全・制約の要点

- 秘密の読み出しコマンドはありません。秘密は書き込みのみで、鍵や原本は Kura の外に出ません。
- 常駐サーバーは 127.0.0.1 限定です。外部公開・TLS 終端・本人確認は未実装です（上記「現在の状態」参照）。
- 鍵ファイルは権限 0600 でちょうど 32 バイト、状態像も 0600 です。symlink や権限の違う入力は理由の語で拒否します。詳細な運用前提は [docs/usage.md](docs/usage.md) の各節を参照してください。
- 検証はダミー秘密とローカル受け口だけで行っています。実在サービスへの本番呼び出しは範囲外です。
- 頼る前に、脅威モデルと限界（[docs/decisions/0001-kura-threat-model-and-scope.md](docs/decisions/0001-kura-threat-model-and-scope.md) と [docs/status.md](docs/status.md)）を確認してください。

## 使い方（最小手順）

Sigil 処理系（https://github.com/goodnasubi/sigil）が必要です。ローカル CLI の実行ファイルは次で作ります。

```
sigil build --raw-argv kura/main.sigil main -o kura-cli
```

1 回の起動で 1 コマンドを実行します（init / put / register / call / requests / status / decide など）。コマンド一覧と運用前提（確認点、鍵更新、バックアップ、書き出し、ファイル入力）は [docs/usage.md](docs/usage.md) を参照してください。常駐サーバーとエージェント向けクライアントの使い方も同文書にあります。一周の実演は [docs/demo/README.md](docs/demo/README.md) です。

## 試験の回し方

リポジトリの根で、Sigil 処理系のパスを渡して実行します（CI も同じ入口を使います）。

```
SIGIL=/path/to/sigil bash tests/run.sh
```

## 文書への案内

- [docs/README.md](docs/README.md) — 文書の索引（まずここ）
- [docs/status.md](docs/status.md) — 状態の記録（各段の実装内容、未実装の残り）
- [docs/usage.md](docs/usage.md) — 使い方の詳細（CLI・常駐サーバー・クライアント）
- [docs/decisions/](docs/decisions/) — ADR（仕様の根拠）
- [docs/demo/README.md](docs/demo/README.md) — デモ手順書
- [llms.txt](llms.txt) — AI エージェント向けの英語の入口

AI エージェントは README 全文ではなく、関係する docs の節だけを読んでください。

## Sigil 一族での位置づけ

- rune-auth: 認証とセッション管理（誰であるか）
- container: 実行の隔離（どこで動かすか）
- forge-attest: 成果物の出所証明（何が作られたか）
- Scan（argus-observe）: 監視とログ収集（何が起きたか）
- Mamoru（vigil-ops）: 障害からの復旧（どう直すか）
- Kura: 秘密の保管と操作の代行（秘密を渡さずに、どう実行させるか）
