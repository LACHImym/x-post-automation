# X Post Automation 🤖

マルチエージェント構造でX(旧Twitter)投稿を毎日自動生成し、Notionに保存するシステム。

## アーキテクチャ

```
orchestrator.py
├── Agent 1: account_analyzer.py   (アカウント分析)
├── Agent 2: news_researcher.py    (ニュースリサーチ)
├── Agent 3: content_generator.py  (投稿文生成)
├── Agent 4: image_prompt_creator.py (画像プロンプト生成)
└── Agent 5: notion_writer.py      (Notion保存)
```

## 必要なAPIキー

| サービス | 用途 | 取得URL |
|---------|------|---------|
| Google Gemini | 分析・生成（無料） | https://aistudio.google.com |
| Notion | データ保存 | https://www.notion.so/my-integrations |
| Tavily | ニュース検索 | https://tavily.com |

## セットアップ

### 1. リポジトリのクローン
```bash
git clone <your-repo-url>
cd x_post_automation
```

### 2. 依存関係のインストール
```bash
pip3 install -r requirements.txt
```

### 3. 環境変数の設定
```bash
cp .env.example .env
# .envを開いてAPIキーを入力
```

### 4. プロフィール設定
`profile_config.json` を編集してXアカウントの情報を入力。

### 5. ローカルテスト
```bash
python3 orchestrator.py
```

## GitHub Actionsでの自動実行

### シークレットの設定
GitHubリポジトリの Settings → Secrets → Actions で以下を設定：
- `GEMINI_API_KEY`
- `NOTION_API_KEY`
- `TAVILY_API_KEY`

毎日7:00 JSTに自動実行されます。

## Notionデータベース構造

| プロパティ | 型 | 内容 |
|-----------|-----|------|
| 名前 | タイトル | 投稿のタイトル |
| ステータス | セレクト | 未着手/投稿/振返 |
| 投稿日 | 日付 | 生成日 |
| ソース元URL | URL | ニュース元URL |
| リサーチ概要 | テキスト | ニュース要約 |
| 画像 | テキスト | 画像生成プロンプト |
