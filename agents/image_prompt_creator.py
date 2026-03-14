"""
エージェント④: 画像参考提案
投稿テーマに関連する実在の名画・作品名を提案します。
（AI画像生成プロンプトではなく、実在作品の推奨）
"""
import json
from groq import Groq
from config import GROQ_API_KEY, GROQ_MODEL

def create_image_prompt(content: dict, news_item: dict) -> dict:
    print(f"🖼️ [Agent 4] 画像参考提案中...")
    client = Groq(api_key=GROQ_API_KEY)

    # 作品解説モードの場合、既にDB作品リストに画像URLがある可能性
    existing_image = news_item.get("image_url", "")
    artwork_name = news_item.get("artwork_name", "")
    artist_name = news_item.get("artist_name", "")

    prompt = f"""あなたは美術史の専門家です。
以下のX投稿内容に添付するのに最適な**実在の美術作品**を提案してください。
AI生成画像ではなく、実在する名画・彫刻・建築物の写真を添付することを前提とします。

【投稿内容】
{content.get('main_tweet', '')}

【題材情報】
タイトル: {news_item.get('title', '')}
{f"作品名: {artwork_name}" if artwork_name else ""}
{f"芸術家: {artist_name}" if artist_name else ""}
{f"既存画像URL: {existing_image}" if existing_image else ""}

【提案の要件】
1. 投稿テーマと直結する実在の作品を第一候補として提案すること
2. 代替案として、テーマに関連する別の有名作品も1-2点提案すること
3. 各作品について、作品名・作者・年代・なぜこの画像が効果的かを説明すること
4. Xで画像をタップして拡大したくなるような視覚的魅力のある作品を選ぶこと

以下のJSONスキーマに従って、必ずJSON形式のみで出力してください：
{{
  "primary_artwork": {{
    "name": "推奨作品名",
    "artist": "作者名",
    "year": "制作年",
    "reason": "この画像が投稿に最適な理由",
    "search_keyword": "Google画像検索で見つけるためのキーワード"
  }},
  "alternatives": [
    {{
      "name": "代替作品名",
      "artist": "作者名",
      "year": "制作年",
      "reason": "代替として適している理由",
      "search_keyword": "検索キーワード"
    }}
  ],
  "image_note": "画像添付時の注意点（著作権、トリミングのコツなど）"
}}"""

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            response_format={"type": "json_object"}
        )

        text = response.choices[0].message.content
        result = json.loads(text)

        # 既存の画像URLがあれば結果に含める
        if existing_image:
            result["existing_image_url"] = existing_image

        primary = result.get("primary_artwork", {})
        print(f"✅ [Agent 4] 画像提案完了 - 推奨: {primary.get('name', '')} ({primary.get('artist', '')})")
        return result

    except json.JSONDecodeError as e:
        print(f"❌ JSONの解析に失敗しました: {e}")
        return {}
    except Exception as e:
        print(f"❌ 予期せぬエラーが発生しました: {e}")
        return {}
