import os
from dotenv import load_dotenv
import json

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
NOTION_API_KEY = os.getenv("NOTION_API_KEY")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

# X (Twitter) API — エンゲージメント取得用（オプション）
X_BEARER_TOKEN = os.getenv("X_BEARER_TOKEN", "")

# ── Notion Database IDs ──
# ニュースネタストック（DBclaude）
NOTION_NEWS_DB_ID = "318ffcbaf9f080ce99dbc84b9f11f65a"
# 作品解説ネタストック（DB作品リスト）
NOTION_ARTWORKS_DB_ID = "142ffcbaf9f080ae8e36cab4961ccafb"
# 投稿保存先（DBX投稿）
NOTION_POSTS_DB_ID = "2deffcbaf9f080a5903de357989fcd20"

GROQ_MODEL = "llama-3.3-70b-versatile"

# 1日の投稿配分
NEWS_POSTS = 1        # ニュースベース投稿数
ARTWORK_POSTS = 2     # 作品解説投稿数
POSTS_PER_RUN = NEWS_POSTS + ARTWORK_POSTS

# PDCA: スタイル参照の設定
STYLE_WINDOW_DAYS = 90    # 直近N日の高評価投稿を参照
STYLE_MAX_EXAMPLES = 10   # 最大参照件数

# エンゲージメント取得の設定
ENGAGEMENT_LOOKBACK_DAYS = 30  # 直近N日の投稿のエンゲージメントを更新

def load_profile():
    path = os.path.join(os.path.dirname(__file__), "profile_config.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

ACCOUNT_PROFILE = load_profile()

REQUIRED_KEYS = ["GROQ_API_KEY", "NOTION_API_KEY", "TAVILY_API_KEY"]
# X_BEARER_TOKENはオプション（エンゲージメント取得機能を使う場合のみ必要）
OPTIONAL_KEYS = ["X_BEARER_TOKEN"]

def validate_config():
    missing = [k for k in REQUIRED_KEYS if not os.getenv(k)]
    if missing:
        print(f"❌ 未設定の環境変数があります: {', '.join(missing)}")
        print(".envファイルを確認してください。")
        return False
    return True
