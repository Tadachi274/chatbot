# 対話エディタの起動手順

ZIPを展開してください。以下のコマンドは、展開した `chatbot` フォルダと同じ階層で実行します。相対インポートと参照表の読み込みに必要なので、展開後のフォルダ構成は維持してください。

## Windows

Python 3.12（64 ビット）をインストールしてください。公式インストーラーで `pip`、`tcl/tk and IDLE`、`py launcher` を有効にします。[Windows での Python インストール手順](https://docs.python.org/3.12/using/windows.html#the-full-installer)

展開先の `README.md` と `requirements.txt` があるフォルダを PowerShell で開き、初回に次を実行します。依存パッケージの取得にはインターネット接続が必要です。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m tkinter
```

Tk の確認ウィンドウが開いたら閉じます。起動するたびに、同じフォルダの PowerShell で次を実行します。

```powershell
$apiKey = Read-Host 'OpenAI APIキー' -AsSecureString
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', $apiKey).Password
.\.venv\Scripts\python.exe -m chatbot.llm_dialogue_editor.main
```

API 認証だけを確認する場合は、最後のコマンドを `.\.venv\Scripts\python.exe -m chatbot.llm_dialogue_editor.check_openai` に置き換えます。

## macOS

Python 3.12（Tkinter付き）を用意してください。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m tkinter
```

Tkの確認ウィンドウが開いたら閉じます。次に、同じターミナルでAPIキーを設定して起動します。以下のキー入力はmacOSの標準シェル（zsh）向けです。

```zsh
read -rs 'OPENAI_API_KEY?OpenAI APIキー: '
echo
export OPENAI_API_KEY
python -m chatbot.llm_dialogue_editor.main
```

API認証の確認だけなら、起動コマンドの代わりに `python -m chatbot.llm_dialogue_editor.check_openai` を実行します。APIキーはZIPに含まれていません。

## 音声と実演

- PCだけで試す場合は、音声生成先を「ChatGPT」、音声再生先を「ノートPC」に切り替えてから対話を生成します。マイクを使う場合は、Windows のマイクのプライバシー設定でデスクトップアプリにマイクへのアクセスを許可してください。macOS では「プライバシーとセキュリティ」で起動元のターミナルにマイクを許可してください。
- AITalkで音声を生成するには別途AITalkのTTSサーバーが、ニコラで再生・動作させるには既存のロボット側サービスとネットワーク接続が必要です。接続先が元の環境と違う場合は `chatbot/robot_style_editor/config.py` の `RUNTIME_ENV_PRESETS` を確認してください。このZIPには外部サービスの実行環境は同梱していません。
- 保存データ・音声キャッシュ・台本の出力先は、使い始めてから作られます。展開先は書き込み可能な場所にしてください。

## 傾聴うなづき

MaAI をアプリと同じ仮想環境にインストールするには、仮想環境を有効にした PowerShell で次を実行してください。

```powershell
python -m pip install "maai==0.2.28" "silero-vad==6.2.0"
```

PCマイクモードでは、Silero VADが発話の開始・終了を判定し、直近の発話をMaAIの傾聴うなづき候補の送信条件にも使います。MaAI用に別のPython環境を指定している場合は、その環境に両方をインストールしてください。

### Windows で shm.dll のエラーが出る場合

次のようなエラーが出る場合は、Visual C++ ランタイムの不足が考えられます。PyTorch の公式 GitHub でも同じ `shm.dll` のエラーが報告されています。[PyTorch のエラー報告](https://github.com/pytorch/pytorch/issues/156620)

```text
[WinError 126] 指定されたモジュールが見つかりません。
Error loading "...\site-packages\torch\lib\shm.dll" or one of its dependencies.
```

**1. Visual C++ Redistributable をインストールする**

一般的な 64bit の Intel・AMD 搭載 Windows PC では、以下から x64 版をダウンロードしてください。

[Microsoft Visual C++ Redistributable（x64）ダウンロード](https://aka.ms/vc14/vc_redist.x64.exe)

[Microsoft 公式説明ページ](https://learn.microsoft.com/ja-jp/cpp/windows/latest-supported-vc-redist/)

1. ダウンロードした `vc_redist.x64.exe` を実行する。
2. インストールする（既に入っている場合は「修復」を選択）。
3. Windows を再起動する。
4. PowerShell を開いて、アプリを使う仮想環境を有効化する。

## 会話とアンケートの持ち出し

`chatbot/llm_dialogue_editor/data/` 内に `save_json/`（会話・要望履歴）と `survey_responses/`（アンケート回答）をまとめて保存します。データ送信時は `data` フォルダ全体をZIPにしてください。参加者情報や要望原文が含まれるので取り扱いに注意してください。

旧バージョンの直下の同名フォルダは、新しい保存先がまだ存在しない場合に起動時にコピーします。元データは残しますが、その後の更新は `data/` 内だけに保存します。既存の新しい保存先への自動統合・上書きはしません。

音声キャッシュはこのフォルダに含まれないため、別PCで実演する際は音声を再準備する必要があります。
