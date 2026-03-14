"""
エージェント①: スタイル参照（PDCA対応版）
NotionのDBX投稿から直近90日の投稿を取得し、
「投稿案」（AI生成）と「投稿文」（手動採用版）を比較分析。
さらにページ本文の「過去の投稿分析」も参照して、
投稿生成のfew-shotスタイルガイドとして提供します。
"""
import json
from datetime import datetime, timedelta
from notion_client import Client
from groq import Groq
from config import (
    GROQ_API_KEY, GROQ_MODEL, NOTION_API_KEY,
    NOTION_POSTS_DB_ID, ACCOUNT_PROFILE,
    STYLE_WINDOW_DAYS, STYLE_MAX_EXAMPLES
)


def analyze_account() -> dict:
    print("🔍 [Agent 1] スタイル参照を開始...")

    notion = Client(auth=NOTION_API_KEY)

    # ── Notionから過去の投稿データを取得 ──
    good_posts, avoid_patterns = _fetch_style_data(notion)

    # ── ページ本文から「過去の投稿分析」を収集 ──
    pdca_analyses = _collect_pdca_analyses(notion, good_posts)

    # ── LLMでスタイルガイドを生成 ──
    client = Groq(api_key=GROQ_API_KEY)

    # ── 手本テキスト: 「投稿文」（採用版）を優先、なければ「投稿案」を使用 ──
    good_posts_text = ""
    if good_posts:
        for i, p in enumerate(good_posts, 1):
            display_text = p.get("adopted_text") or p.get("draft_text", "")
            good_posts_text += f"\n--- 手本{i} (いいね{p['likes']}) ---\n{display_text}\n"
    else:
        good_posts_text = "（まだ高評価投稿データがありません。初回実行のためプロフィール情報から推定します）"

    avoid_text = ""
    if avoid_patterns:
        for i, p in enumerate(avoid_patterns, 1):
            display_text = p.get("adopted_text") or p.get("draft_text", "")
            avoid_text += f"\n--- 回避例{i} (いいね{p['likes']}) ---\n{display_text}\n"

    # ── AI案 vs 採用版の比較データ ──
    comparison_text = ""
    compared_count = 0
    for p in good_posts:
        draft = p.get("draft_text", "")
        adopted = p.get("adopted_text", "")
        if draft and adopted and draft != adopted:
            compared_count += 1
            comparison_text += f"\n--- 比較{compared_count} (いいね{p['likes']}) ---"
            comparison_text += f"\n[AI投稿案]\n{draft}\n"
            comparison_text += f"\n[実際の採用文]\n{adopted}\n"
            if compared_count >= 5:
                break

    # ── PDCA分析テキスト ──
    pdca_text = ""
    if pdca_analyses:
        for i, analysis in enumerate(pdca_analyses[:3], 1):
            pdca_text += f"\n--- PDCA分析{i} ---\n{analysis}\n"

    prompt = f"""あなたはXアカウントの投稿スタイル分析の専門家です。
以下のアカウント情報と過去の投稿実績を分析し、今後の投稿生成に活用するスタイルガイドを作成してください。

【アカウント情報】
{json.dumps(ACCOUNT_PROFILE, ensure_ascii=False, indent=2)}

【高評価投稿（手本にすべきスタイル）】
{good_posts_text}

【低評価投稿（避けるべきパターン）】
{avoid_text if avoid_text else "（データなし）"}

【AI投稿案 vs 実際の採用文の比較（最重要）】
{comparison_text if comparison_text else "（比較データなし。初回実行または修正なし）"}

この比較から「私がAI案をどう修正したか」を深く分析してください。
修正された箇所こそが「私が求めるスタイル」のヒントです。以下の観点で分析すること：
- 削除された表現 → 避けるべきパターン
- 追加・書き換えられた表現 → 再現すべきパターン
- 語順の変更 → 好まれる文の流れ
- トーンの変化 → 最適なトーン

【過去の投稿分析（PDCAフィードバック）】
{pdca_text if pdca_text else "（分析データなし）"}

【分析タスク】
上記すべての情報（特にAI案と採用文の比較）を統合的に分析し、
今後の投稿生成で再現すべきスタイルガイドを作成してください。

以下のJSONスキーマに従って、必ずJSON形式のみで出力してください：
{{
  "style_patterns": [
    "高評価投稿・採用文に共通するパターン1",
    "高評価投稿・採用文に共通するパターン2",
    "高評価投稿・採用文に共通するパターン3"
  ],
  "avoid_patterns": [
    "低評価投稿・AI案から削除されたパターン1",
    "低評価投稿・AI案から削除されたパターン2"
  ],
  "optimal_tone": "採用文から読み取れる最適なトーン・文体の詳細な説明",
  "structure_template": "採用文から読み取れる推奨投稿構成テンプレート",
  "editing_tendencies": [
    "AI案→採用文で繰り返し見られる修正傾向1",
    "AI案→採用文で繰り返し見られる修正傾向2"
  ],
  "engagement_tips": [
    "エンゲージメントを高めるための具体的なコツ1",
    "エンゲージメントを高めるための具体的なコツ2"
  ],
  "few_shot_examples": ["手本とすべき採用文テキスト1", "採用文テキスト2"]
}}"""

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            response_format={"type": "json_object"}
        )

        result = json.loads(response.choices[0].message.content)

        # 元の高評価投稿テキストもそのまま渡す（Agent 3のfew-shotに使う）
        # 採用文がある場合はそちらを優先してfew-shotに使用
        raw_good_posts = []
        for p in good_posts:
            raw_good_posts.append({
                "text": p.get("adopted_text") or p.get("draft_text", ""),
                "likes": p.get("likes", 0)
            })
        result["raw_good_posts"] = raw_good_posts

        print(f"✅ [Agent 1] スタイル参照完了（手本{len(good_posts)}件, 回避{len(avoid_patterns)}件, 比較{compared_count}件, PDCA{len(pdca_analyses)}件）")
        return result

    except Exception as e:
        print(f"❌ [Agent 1] エラー: {e}")
        return {
            "style_patterns": [],
            "avoid_patterns": [],
            "optimal_tone": ACCOUNT_PROFILE.get("tone", ""),
            "structure_template": "",
            "editing_tendencies": [],
            "engagement_tips": [],
            "few_shot_examples": [],
            "raw_good_posts": []
        }


def _fetch_style_data(notion) -> tuple:
    """
    NotionのDBX投稿から直近90日の投稿を取得し、
    高評価（手本）と低評価（回避）に分類して返す。
    「投稿案」（AI生成）と「投稿文」（手動採用版）の両方を取得。
    """
    try:
        cutoff_date = (datetime.now() - timedelta(days=STYLE_WINDOW_DAYS)).strftime("%Y-%m-%d")

        # 直近90日の投稿を取得（投稿済み or フィードバック済み）
        response = notion.databases.query(
            database_id=NOTION_POSTS_DB_ID,
            filter={
                "and": [
                    {
                        "property": "日付",
                        "date": {"on_or_after": cutoff_date}
                    },
                    {
                        "or": [
                            {"property": "ステータス", "status": {"equals": "投稿済み"}},
                            {"property": "ステータス", "status": {"equals": "フィードバック"}}
                        ]
                    }
                ]
            },
            sorts=[{"property": "いいね", "direction": "descending"}]
        )

        posts = []
        for page in response.get("results", []):
            props = page.get("properties", {})
            page_id = page["id"]

            # AI生成の投稿案
            draft_prop = props.get("投稿案", {}).get("rich_text", [])
            draft_text = draft_prop[0].get("plain_text", "") if draft_prop else ""

            # 実際に採用した投稿文
            adopted_prop = props.get("投稿文", {}).get("rich_text", [])
            adopted_text = adopted_prop[0].get("plain_text", "") if adopted_prop else ""

            # どちらもない場合はスキップ
            if not draft_text and not adopted_text:
                continue

            # いいね数を取得
            likes = props.get("いいね", {}).get("number") or 0
            impressions = props.get("インプレッション", {}).get("number") or 0
            reposts = props.get("リポスト", {}).get("number") or 0
            saves = props.get("保存", {}).get("number") or 0

            # 振り返りコメントを取得
            review_prop = props.get("振り返り", {}).get("rich_text", [])
            review = review_prop[0].get("plain_text", "") if review_prop else ""

            # 分析タグ
            tags_prop = props.get("分析タグ", {}).get("multi_select", [])
            tags = [t.get("name", "") for t in tags_prop]

            posts.append({
                "page_id": page_id,
                "draft_text": draft_text,
                "adopted_text": adopted_text,
                "likes": likes,
                "impressions": impressions,
                "reposts": reposts,
                "saves": saves,
                "review": review,
                "tags": tags
            })

        if not posts:
            print("  ℹ️ DBX投稿にデータがまだありません（初回実行）")
            return [], []

        # 高評価: いいね数上位をSTYLE_MAX_EXAMPLES件
        good_posts = posts[:STYLE_MAX_EXAMPLES]

        # 低評価: いいね数が平均以下で、かつデータがある場合
        if len(posts) >= 5:
            avg_likes = sum(p["likes"] for p in posts) / len(posts)
            avoid_patterns = [p for p in posts if p["likes"] < avg_likes * 0.5][:3]
        else:
            avoid_patterns = []

        print(f"  📊 {len(posts)}件の投稿から手本{len(good_posts)}件・回避{len(avoid_patterns)}件を取得")
        return good_posts, avoid_patterns

    except Exception as e:
        print(f"  ⚠️ Notion読み取りエラー: {e}")
        return [], []


def _collect_pdca_analyses(notion, posts: list) -> list:
    """
    高評価投稿のページ本文から「過去の投稿分析」セクションのテキストを収集する。
    """
    analyses = []
    for p in posts[:5]:
        page_id = p.get("page_id", "")
        if not page_id:
            continue
        analysis = _fetch_page_analysis(notion, page_id)
        if analysis:
            analyses.append(analysis)

    if analyses:
        print(f"  📝 PDCA分析{len(analyses)}件を取得")
    return analyses


def _fetch_page_analysis(notion, page_id: str) -> str:
    """ページ本文から「過去の投稿分析」セクションのテキストを抽出"""
    try:
        blocks = notion.blocks.children.list(block_id=page_id)
        results = blocks.get("results", [])

        in_analysis_section = False
        analysis_lines = []

        for block in results:
            block_type = block.get("type", "")

            # 見出しブロックのテキストを取得
            if block_type in ("heading_1", "heading_2", "heading_3"):
                rich_text = block.get(block_type, {}).get("rich_text", [])
                heading_text = rich_text[0].get("plain_text", "") if rich_text else ""

                if "過去の投稿分析" in heading_text:
                    in_analysis_section = True
                    continue
                elif in_analysis_section:
                    # 別の見出しに到達したら収集終了
                    break

            # 分析セクション内のテキストを収集
            if in_analysis_section:
                if block_type == "paragraph":
                    rich_text = block.get("paragraph", {}).get("rich_text", [])
                    text = "".join(rt.get("plain_text", "") for rt in rich_text)
                    if text:
                        analysis_lines.append(text)
                elif block_type == "bulleted_list_item":
                    rich_text = block.get("bulleted_list_item", {}).get("rich_text", [])
                    text = "".join(rt.get("plain_text", "") for rt in rich_text)
                    if text:
                        analysis_lines.append(f"・{text}")

        return "\n".join(analysis_lines) if analysis_lines else ""

    except Exception as e:
        # ページ本文の取得に失敗しても処理は継続
        return ""
