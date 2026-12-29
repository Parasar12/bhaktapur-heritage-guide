import os
import json
import html
import hashlib
import pandas as pd
import streamlit as st
from google import genai
from google.genai import types

from photo_guide import (PhotoReport, load_details, build_photo_prompt,
                         check_report, build_question_prompt)

# ---------- Page setup ----------
st.set_page_config(page_title="Bhaktapur Heritage Guide", page_icon="🛕", layout="centered")

# Models to try, in order. If one is busy, we try the next one.
MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]

# Approximate map locations of each place (latitude, longitude)
LOCATIONS = {
    "Changu Narayan Temple": (27.7163, 85.4279),
    "Bhaktapur Durbar Square": (27.6720, 85.4281),
    "55 Window Palace": (27.6723, 85.4286),
    "Nyatapola Temple": (27.6713, 85.4294),
    "Dattatreya Square": (27.6733, 85.4352),
    "Pottery Square": (27.6703, 85.4275),
}

# Questions shown as buttons when the chat starts
SUGGESTED_QUESTIONS = [
    "How old is Changu Narayan Temple?",
    "I like art and crafts. Where should I go?",
    "I have only 3 hours. Plan my visit.",
    "न्यातपोल मन्दिर कसले बनाएको हो?",
]

# Languages a tourist can choose in the translator.
# Left: what the visitor sees. Right: the name we give the AI.
TOURIST_LANGUAGES = {
    "中文 (Chinese)": "Simplified Chinese",
    "English": "English",
    "हिन्दी (Hindi)": "Hindi",
    "日本語 (Japanese)": "Japanese",
    "한국어 (Korean)": "Korean",
    "ไทย (Thai)": "Thai",
    "Français (French)": "French",
    "Deutsch (German)": "German",
    "Español (Spanish)": "Spanish",
}


# ---------- Load the data (only once, then remembered) ----------
@st.cache_data
def load_knowledge():
    knowledge = ""
    places = []
    for filename in sorted(os.listdir("data")):
        if filename.endswith(".txt"):
            with open("data/" + filename, encoding="utf-8") as f:
                text = f.read()
            knowledge += text + "\n\n"
            # The first line of each file is "Place: <name>"
            places.append(text.split("\n")[0].replace("Place: ", ""))
    return knowledge, places


@st.cache_resource
def get_client():
    # Give up on a model if it doesn't answer within 30 seconds
    return genai.Client(http_options=types.HttpOptions(timeout=30000))


@st.cache_data
def load_visual_details():
    return load_details()


knowledge, places = load_knowledge()
visual_details = load_visual_details()
client = get_client()


# ---------- Remember things while the page is open ----------
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant",
         "content": "Namaste! 🙏 I'm your Bhaktapur heritage guide. "
                    "Ask me anything, or tap a question below to start."}
    ]


def ask(question):
    """Save a question so it gets answered on this run of the page."""
    st.session_state.pending_question = question
    st.session_state.mode = "🛕 Heritage guide"


# ---------- Features (modes) ----------
MODE_INFO = [
    ("guide", "🛕 Heritage guide", "Chat with your AI guide"),
    ("photo", "📸 What is this?", "Get your photo explained"),
    ("talk", "🗣️ Talk to locals", "Translate a conversation"),
]

if "mode" not in st.session_state:
    st.session_state.mode = "🛕 Heritage guide"


def set_mode(new_mode):
    st.session_state.mode = new_mode


# Make the feature buttons large, like cards
st.markdown("""
<style>
[class*="st-key-mode_"] button {
    min-height: 80px;
    border-radius: 14px;
}
[class*="st-key-mode_"] button p {
    font-size: 18px;
    font-weight: 600;
}
</style>
""", unsafe_allow_html=True)


# ---------- Sidebar ----------
with st.sidebar:
    st.header("📍 Explore a place")
    st.caption("Tap a place to learn about it")
    for place in places:
        # Use only the main name, e.g. "Pottery Square" instead of "Pottery Square (Talako / Talakwa)"
        short_name = place.split(" (")[0]
        st.button(short_name, key="place_" + short_name, use_container_width=True,
                  on_click=ask, args=(f"Tell me about {short_name}.",))

    st.divider()
    if st.button("🔄 Start a new chat", use_container_width=True):
        st.session_state.messages = st.session_state.messages[:1]
        st.rerun()

    st.divider()
    st.caption("Answers come only from verified sources (UNESCO, Wikipedia, "
               "travel guides). Fees and timings can change, so please confirm on site.")
    st.caption("Built by Parasar Neupane · Changu Narayan, Bhaktapur")


# ---------- Header ----------
st.title("🛕 Bhaktapur Heritage Guide")
st.markdown("Your AI tour guide to Bhaktapur's temples, squares and crafts. "
            "**Ask in any language.**")

col1, col2, col3 = st.columns(3)
col1.metric("Heritage places", len(places))
col2.metric("UNESCO sites", 2)
col3.metric("Languages", "Any")

# The three features, as big cards
feature_columns = st.columns(3)
for column, (slug, label, description) in zip(feature_columns, MODE_INFO):
    with column:
        is_active = st.session_state.mode == label
        st.button(label, key="mode_" + slug, use_container_width=True,
                  type="primary" if is_active else "secondary",
                  on_click=set_mode, args=(label,))
        st.markdown(f"<p style='text-align:center; font-size:13px; opacity:0.75;'>{description}</p>",
                    unsafe_allow_html=True)

st.divider()
mode = st.session_state.mode


# =====================================================================
# MODE 1: HERITAGE GUIDE (chat)
# =====================================================================
def build_prompt(question):
    # Include the last few messages so the guide understands follow-up questions
    history = ""
    for message in st.session_state.messages[-6:]:
        speaker = "Visitor" if message["role"] == "user" else "Guide"
        history += f"{speaker}: {message['content']}\n"

    return f"""You are a friendly tour guide for Bhaktapur, Nepal.
Answer the visitor's question using ONLY the information below.
If the answer is not in the information, say you don't know.
Reply in the same language the visitor uses.
Keep answers clear and well organised. Use short paragraphs or bullet points.

INFORMATION:
{knowledge}

CONVERSATION SO FAR:
{history}

VISITOR'S NEW QUESTION: {question}"""


def stream_answer(prompt):
    """Yield the answer piece by piece, trying backup models if one is busy."""
    for model_name in MODELS:
        started = False
        try:
            stream = client.models.generate_content_stream(model=model_name, contents=prompt)
            for chunk in stream:
                if chunk.text:
                    started = True
                    yield chunk.text
            return  # finished successfully
        except Exception:
            if started:
                return  # we already showed part of an answer, so stop here
            continue  # this model is busy, try the next one
    yield "Sorry, I couldn't reach the AI right now. Please try again in a minute."


if mode == "🛕 Heritage guide":
    with st.expander("🗺️ Map of the places"):
        map_data = pd.DataFrame(
            [{"lat": lat, "lon": lon} for lat, lon in LOCATIONS.values()]
        )
        st.map(map_data, zoom=12)
        st.caption("Locations are approximate.")

    # Show the conversation so far
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # Suggested question buttons, shown only at the start
    if len(st.session_state.messages) == 1:
        st.write("**Try asking:**")
        columns = st.columns(2)
        for i, suggestion in enumerate(SUGGESTED_QUESTIONS):
            columns[i % 2].button(suggestion, key=f"suggest_{i}", use_container_width=True,
                                  on_click=ask, args=(suggestion,))

    # A question can come from the chat box OR from a button
    typed_question = st.chat_input("Ask about Bhaktapur's heritage...")
    question = typed_question or st.session_state.pop("pending_question", None)

    if question:
        prompt = build_prompt(question)

        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            answer = st.write_stream(stream_answer(prompt))

        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.rerun()


# =====================================================================
# MODE 2: TALK TO LOCALS (two-way translator)
# =====================================================================
def translate(text, target_language):
    """Translate text and return (translation, pronunciation), or None if the AI is unavailable."""
    prompt = f"""Translate the text below into {target_language}.
It is part of a conversation between a tourist and a local person in Bhaktapur, Nepal,
for example a shopkeeper, taxi driver or temple caretaker.
Keep the translation natural, polite and simple, the way people really speak.

Return JSON with exactly two keys:
"translation": the translation, written in the normal script of {target_language}
"pronunciation": how to say the translation out loud, written in English letters

TEXT: {text}"""

    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            data = json.loads(response.text)
            return data.get("translation", ""), data.get("pronunciation", "")
        except Exception:
            continue  # this model is busy (or gave a bad reply), try the next one
    return None


def show_big(translation, pronunciation, flag):
    """Show a translation in large text so the other person can read it easily."""
    st.markdown(
        f"""<div style="font-size:30px; line-height:1.4; padding:18px 22px;
        background:#F3E6D3; border-left:6px solid #A63A2B; border-radius:12px;">
        {flag} {html.escape(translation)}</div>""",
        unsafe_allow_html=True,
    )
    if pronunciation:
        st.caption("🔊 Say it like this: " + pronunciation)


if mode == "🗣️ Talk to locals":
    st.subheader("🗣️ Talk to locals")
    st.write("Chat with shopkeepers, drivers and temple caretakers, even if you don't share a language. "
             "Type, then **show your screen** to the other person.")

    language_label = st.selectbox("Your language", list(TOURIST_LANGUAGES.keys()))
    tourist_language = TOURIST_LANGUAGES[language_label]

    # ----- Tourist -> Local -----
    st.markdown("#### 1️⃣ You say")
    tourist_text = st.text_area(f"Type in {tourist_language}", key="tourist_text",
                                placeholder="e.g. 这个多少钱？  /  How much is this?")
    if st.button("Translate to Nepali 🇳🇵", type="primary", use_container_width=True):
        if tourist_text.strip():
            with st.spinner("Translating..."):
                result = translate(tourist_text, "Nepali")
            st.session_state.to_local = result if result else ("error", "")
        else:
            st.warning("Please type something first.")

    if "to_local" in st.session_state:
        translation, pronunciation = st.session_state.to_local
        if translation == "error":
            st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        else:
            st.write("**Show this to the local person:**")
            show_big(translation, pronunciation, "🇳🇵")

    st.divider()

    # ----- Local -> Tourist -----
    st.markdown("#### 2️⃣ They reply")
    local_text = st.text_area("स्थानीय व्यक्ति यहाँ नेपालीमा लेख्नुहोस् (Local person types in Nepali here)",
                              key="local_text", placeholder="जस्तै: यो पाँच सय रुपैयाँ हो।")
    if st.button(f"Translate to {tourist_language}", type="primary", use_container_width=True):
        if local_text.strip():
            with st.spinner("Translating..."):
                result = translate(local_text, tourist_language)
            st.session_state.to_tourist = result if result else ("error", "")
        else:
            st.warning("कृपया पहिले केही लेख्नुहोस्। (Please type something first.)")

    if "to_tourist" in st.session_state:
        translation, pronunciation = st.session_state.to_tourist
        if translation == "error":
            st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        else:
            st.write("**They said:**")
            show_big(translation, "", "💬")

    st.caption("Translations are made by AI and may not be perfect. "
               "For prices and important details, double-check with the person.")


# =====================================================================
# MODE 3: WHAT IS THIS? (photo recognition)
# =====================================================================
PLACE_NAMES = [place.split(" (")[0] for place in places]


def ask_about_image(image_bytes, mime_type, prompt, config=None):
    """Send a photo and a prompt to the AI. Yields each model's reply until one is usable."""
    image = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name, contents=[image, prompt], config=config)
            if response.text:
                yield response.text
        except Exception:
            continue  # this model is busy, try the next one


def describe_photo(image_bytes, mime_type, reply_language):
    """Describe what is in the photo. Returns a checked report, or None if the AI is unavailable."""
    prompt = build_photo_prompt(PLACE_NAMES, knowledge, visual_details, reply_language)
    config = types.GenerateContentConfig(response_mime_type="application/json",
                                         response_schema=PhotoReport)
    for reply in ask_about_image(image_bytes, mime_type, prompt, config):
        try:
            return check_report(json.loads(reply), PLACE_NAMES, visual_details)
        except (ValueError, AttributeError, TypeError):
            continue  # not a proper report, try the next model
    return None


def answer_photo_question(image_bytes, mime_type, question, place, reply_language):
    """Answer a question about the photo. Returns the answer, or None if the AI is unavailable."""
    prompt = build_question_prompt(question, place, knowledge, visual_details, reply_language)
    return next(ask_about_image(image_bytes, mime_type, prompt), None)


def remembered(key, spinner_text, work):
    """Run work() once per key, so the same photo is not sent to the AI on every page refresh."""
    results = st.session_state.setdefault("photo_results", {})
    if key not in results:
        with st.spinner(spinner_text):
            results[key] = work()
    if results[key] is None:
        st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        st.button("🔄 Try again", key="retry_" + key, on_click=results.pop, args=(key, None))
    return results[key]


def show_report(report):
    place = report["place"]
    if place != "unknown":
        badge = {"high": "🟢 High", "medium": "🟡 Medium"}[report["confidence"]]
        st.success(f"📍 **{place}** · Confidence: {badge}")
    elif report["possible_place"]:
        st.info(f"🤔 This might be **{report['possible_place']}**, but I'm not sure enough to tell you its history.")
    else:
        st.info("🤔 I don't recognise this as one of the places I have verified information about.")

    st.markdown("#### 👁️ What I see")
    st.markdown(report["overview"])
    for detail in report["details"]:
        with st.container(border=True):
            where = f"**{detail['where']}:** " if detail["where"] else ""
            st.markdown(where + detail["what"])
            if detail["meaning"]:
                st.markdown(f"📖 {detail['meaning']} [Source]({detail['source']})")

    st.markdown("#### ✅ Verified history")
    if report["history"]:
        st.markdown(report["history"])
    else:
        st.markdown("I have no verified history for this photo, so I won't guess.")
        if place == "unknown" and any(detail["meaning"] for detail in report["details"]):
            st.caption("The 📖 notes above explain Nepali architecture in general, not this building.")


def use_photo_from(source):
    st.session_state.photo_source = source


if mode == "📸 What is this?":
    st.subheader("📸 What is this?")
    st.write("Take or upload a photo of a temple, square or statue, and I'll describe what is in it.")

    reply_label = st.selectbox("Reply in", list(TOURIST_LANGUAGES.keys()), index=1, key="photo_language")
    reply_language = TOURIST_LANGUAGES[reply_label]

    upload_tab, camera_tab = st.tabs(["🖼️ Upload a photo", "📷 Take a photo"])
    with upload_tab:
        uploaded = st.file_uploader("Choose a photo", type=["jpg", "jpeg", "png", "webp"],
                                    on_change=use_photo_from, args=("upload",))
    with camera_tab:
        captured = st.camera_input("Point your camera at a place",
                                   on_change=use_photo_from, args=("camera",))

    # If there are two photos, use the newest one
    if st.session_state.get("photo_source") == "upload":
        photo = uploaded or captured
    else:
        photo = captured or uploaded

    if photo is not None:
        st.image(photo, use_container_width=True)
        image_bytes = photo.getvalue()
        mime_type = photo.type or "image/jpeg"

        # A short fingerprint of the photo and language, so an old answer is never shown for a new photo
        photo_id = hashlib.md5(image_bytes + reply_language.encode("utf-8")).hexdigest()

        # No button: the description starts as soon as there is a photo
        report = remembered(photo_id, "Looking at your photo...",
                            lambda: describe_photo(image_bytes, mime_type, reply_language))

        if report:
            show_report(report)
            place = report["place"]

            st.divider()
            photo_question = st.text_input(
                "❓ Ask something about this photo",
                placeholder="e.g. What are the statues on the stairs?  /  How old is this?",
                key="photo_question_" + photo_id,
            ).strip()
            if photo_question:
                question_id = hashlib.md5((photo_id + photo_question).encode("utf-8")).hexdigest()
                answer = remembered(question_id, "Thinking...",
                                    lambda: answer_photo_question(image_bytes, mime_type, photo_question,
                                                                  place, reply_language))
                if answer:
                    st.markdown(answer)

            if place != "unknown":
                st.button(f"💬 Ask the guide more about {place}", use_container_width=True,
                          on_click=ask, args=(f"Tell me more about {place}.",))

    st.caption("Photo descriptions are made by AI and can be wrong, especially with unclear photos. "
               "Each photo is sent to Google's Gemini AI as soon as you add it.")
