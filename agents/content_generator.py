"""
エージェント③: 投稿文生成
リサーチ結果 + スタイルガイド（few-shot）をもとにX投稿文を生成します。
"""
import json
from groq import Groq
from config import GROQ_API_KEY, GROQ_MODEL, ACCOUNT_PROFILE

def generate_content(news_item: dict, style_guide: dict, post_number: int = 1) -> dict:
    print(f"✍️ [Agent 3] 投稿文生成中...")
    client = Groq(api_key=GROQ_API_KEY)

    # ── few-shot: 高評価投稿の実例をプロンプトに挿入 ──
    few_shot_text = ""
    raw_posts = style_guide.get("raw_good_posts", [])
    if raw_posts:
        few_shot_text = "\n【手本となる過去の高評価投稿（このトーン・構成を参考にすること）】"
        for i, p in enumerate(raw_posts[:3], 1):
            few_shot_text += f"\n--- 手本{i} (いいね{p.get('likes', 0)}) ---\n{p.get('text', '')}\n"

    few_shot_examples = style_guide.get("few_shot_examples", [])
    if few_shot_examples and not raw_posts:
        few_shot_text = "\n【手本となる投稿スタイル】"
        for i, ex in enumerate(few_shot_examples[:3], 1):
            few_shot_text += f"\n--- 手本{i} ---\n{ex}\n"

    # ── スタイルガイドの情報 ──
    style_patterns = style_guide.get("style_patterns", [])
    avoid_patterns = style_guide.get("avoid_patterns", [])
    editing_tendencies = style_guide.get("editing_tendencies", [])
    style_info = ""
    if style_patterns:
        style_info += "\n【再現すべきパターン】\n" + "\n".join(f"・{p}" for p in style_patterns)
    if avoid_patterns:
        style_info += "\n【避けるべきパターン】\n" + "\n".join(f"・{p}" for p in avoid_patterns)
    if editing_tendencies:
        style_info += "\n【過去のAI案に対する修正傾向（最重要：この傾向を先回りして反映すること）】\n" + "\n".join(f"・{t}" for t in editing_tendencies)


    # ── ソースタイプに応じた指示 ──
    source_type = news_item.get("source_type", "news")
    if source_type == "artwork":
        type_instruction = """【投稿タイプ: 作品解説】
この投稿は「作品解説」タイプです。最もバズるパターンは以下の通りです：
- 日常接点型：「サイゼリヤのアレは実は…」のように身近なものとアートの接点を見せる
- 意外な事実型：「最後の晩餐の登場人物の名前、実は…」のように誰もが知る名画の意外な側面
- 愛らしい発見型：マイナー作品の魅力を「〇〇が愛らしすぎる」のようにシンプルに伝える
純粋な美術の面白さ・美しさ・驚きを伝えることに徹してください。"""
    else:
        type_instruction = """【投稿タイプ: ニュース解説】
この投稿は「ニュース」タイプです。今起きている美術界の動きを、
教養として面白く伝えることに徹してください。"""

    prompt = f"""あなたはX(旧Twitter)で美術史の投稿を専門とするライターです。
以下の情報をもとに、読者が思わず唸るような知的好奇心を刺激する投稿を作成してください。

【アカウント情報】
名前: {ACCOUNT_PROFILE.get('display_name', '')}
テーマ: {', '.join(ACCOUNT_PROFILE.get('main_topics', []))}
トーン: {style_guide.get('optimal_tone', ACCOUNT_PROFILE.get('tone', ''))}

{type_instruction}

【インプット情報（題材）】
タイトル: {news_item.get('title', '')}
詳細情報: {news_item.get('summary', '')}
要点: {json.dumps(news_item.get('key_facts', []), ensure_ascii=False)}
背景: {news_item.get('context', '')}
{f"芸術家: {news_item.get('artist_name', '')}" if news_item.get('artist_name') else ""}
{f"制作年: {news_item.get('year', '')}" if news_item.get('year') else ""}
{few_shot_text}
{style_info}

【投稿の厳格な要件（絶対に守ること）】
1. 情報の解像度（超重要）: ディテール（時代背景、画家の苦悩、マニアックな事実、具体的な作品名など）を絶対に要約で削らないこと。
2. 禁止ワード: 「ビジネスパーソン」「仕事術」「効率化」「〜な人必見」などの安易なビジネス用語は使用禁止。
3. 構成の黄金パターン (250〜400文字程度):
   - 1行目（フック）: 意外性のある事実や、常識を覆す問いかけ
   - 本文（美術史ファクト）: 情報を省略せず豊かに描写
   - 応用: 現代の「ものの見方」や「感性」にどう繋がるかを1文でサラッと
   - 末尾（CTA）: フォロワーの感性や意見を問う上品な質問
4. ハッシュタグ: 3〜5個。

以下のJSONスキーマに従って、必ずJSON形式のみで出力してください：
{{
  "main_tweet": "メインの投稿本文（段落分けを含む完成版）",
  "hashtags": ["#ハッシュタグ1", "#ハッシュタグ2", "#ハッシュタグ3"],
  "hook": "冒頭のフック部分の解説",
  "cta": "リプライを誘発するための質問部分"
}}"""

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.6,
            response_format={"type": "json_object"}
        )

        text = response.choices[0].message.content
        result = json.loads(text)
        print(f"✅ [Agent 3] 投稿文生成完了: {result.get('main_tweet', '')[:30]}...")
        return result

    except json.JSONDecodeError as e:
        print(f"❌ JSONの解析に失敗しました: {e}")
        return {}
    except Exception as e:
        print(f"❌ 予期せぬエラーが発生しました: {e}")
        return {}
